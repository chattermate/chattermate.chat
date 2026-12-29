"""
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

Running a widget reply that paused on host actions.

When the model calls an action, the run pauses (agno external execution). Each
call is recorded in agent_action_calls and sent to the page one at a time, in
the order the model made them. The page answers with action_result; once every
call of the step has an outcome, the run resumes on whichever worker received
the last answer. Nothing waits on a socket in between, so a reconnect or a
second worker never loses a reply.

An action an installed extension runs on the server (server_actions.py) takes
the same path, except that the widget only asks the visitor: on a yes the
server runs it, and the page never does.
"""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Set
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents.chat_agent import ChatResponse
from app.agents.host_actions import server_actions
from app.agents.host_actions.server_actions import (
    ActionFailed, Approval, Refusal, ServerAction, ServerActionContext,
)
from app.agents.host_actions.turns import (
    CARD_EXPIRED_TEXT, CARD_PASSED_OVER_TEXT, PausedTurn, args_hash, argument_problem, invalid_args_text,
    outcome_block, result_text,
)
from app.core.encryption import decrypt_value, encrypt_value
from app.core.config import settings
from app.channels.app_hooks import load_extensions
from app.core.logger import get_logger
from app.core.socketio import sio
from app.database import close_session, session_off_loop
from app.models.agent_action import ActionCallStatus, ActionConfirmPolicy, AgentAction, AgentActionCall
from app.repositories.agent_action import AgentActionRepository
from app.repositories.agent_action_call import AgentActionCallRepository
from app.repositories.chat import ChatRepository
from app.repositories.widget import WidgetRepository
from app.services.confirm_text import fill_confirm_text
from app.services.reply_turns import writing_reply
from app.services.widget_embed_policy import allows_embedder
from app.services.journey_runtime import step_actions_hint
from app.services.widget_journeys import sync_journey
from app.services.widget_reply import WIDGET_NAMESPACE, build_widget_agent, deliver_ai_reply, emit_bot_typing

logger = get_logger(__name__)

# Expired turns being finished after a reconnect, kept so the tasks aren't collected.
_finishing: Set[asyncio.Task] = set()

# Socket-session keys this module owns.
OFFERED_KEY = 'host_action_names'
PAUSES_KEY = 'host_action_pauses'
# Turn events refused server actions asked the reply to show (Refusal.show)
SHOW_KEY = 'host_action_show'

# Statuses the page may report for a call.
PAGE_OUTCOMES = {
    'ok': ActionCallStatus.OK,
    'error': ActionCallStatus.ERROR,
    'declined': ActionCallStatus.DECLINED,
    'timeout': ActionCallStatus.TIMEOUT,
    'unanswered': ActionCallStatus.UNANSWERED,
}
# What the visitor's card can end with when the server runs the action
CARD_OUTCOMES = ('declined', 'timeout', 'unanswered')

ACTIONS_LIMIT_NOTE = (
    "Do not call any more app actions for this message. Answer the user now "
    "with what you have."
)
UNFINISHED_REPLY = "I couldn't finish that in the app. Please try again."

# A server-run action that couldn't be checked or run, for whatever reason
SERVER_ACTION_UNAVAILABLE = "That couldn't be done just now."
NOT_OFFERED_TEXT = "Not run, and the user was not asked: {reason}"


def _uuid(value: Any) -> UUID:
    """Socket sessions hold ids as UUIDs or strings, depending on where they came from."""
    return value if isinstance(value, UUID) else UUID(str(value))


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# --- What the page may offer -------------------------------------------------

def page_may_offer_actions(db: Session, widget_id: str, host_origin: Optional[str]) -> bool:
    """Actions run only on a site the widget is limited to: it must have
    allowed domains, and the page's origin must be one of them."""
    widget = WidgetRepository(db).get_widget(widget_id)
    if not widget or not widget.allowed_domains or not host_origin:
        return False
    return allows_embedder(db, widget.allowed_domains, widget.organization_id, host_origin)


def register_page_actions(db: Session, session: dict, names: Iterable[str]) -> List[str]:
    """Record which declared, enabled actions this page supplied code for, and
    return their names. Unknown or disabled names are ignored."""
    repo = AgentActionRepository(db)
    actions = repo.enabled_by_names(_uuid(session['agent_id']), names)
    repo.touch_registered(actions)
    offered = [a.name for a in actions]
    session[OFFERED_KEY] = offered
    return offered


def offered_actions(db: Session, session: dict) -> List[AgentAction]:
    """The actions to give the model this turn: what the page registered and
    is still declared and enabled."""
    names = session.get(OFFERED_KEY) or []
    return AgentActionRepository(db).enabled_by_names(_uuid(session['agent_id']), names)


# --- Pausing and dispatching -------------------------------------------------

def _action_of(call: AgentActionCall, db: Session) -> Optional[AgentAction]:
    """The declared action a call names; None for a server-run one, or one deleted since."""
    return AgentActionRepository(db).get(call.agent_id, call.action_id) if call.action_id else None


def _call_args(call: AgentActionCall) -> Dict[str, Any]:
    if not call.args_ciphertext:
        return {}
    try:
        return json.loads(decrypt_value(call.args_ciphertext) or "{}")
    except (ValueError, TypeError):
        return {}


def _request_payload(call: AgentActionCall, action: Optional[AgentAction], session: dict) -> dict:
    return {
        'call_id': str(call.id),
        'name': call.action_name,
        'label': action.label if action else call.action_name,
        'args': _call_args(call),
        # An action deleted since the call was made asks first, to be safe.
        'confirm': action.confirm if action else ActionConfirmPolicy.ALWAYS.value,
        # From the business's declaration and the page's context only: the
        # model's call can't set it.
        'confirm_text': fill_confirm_text(action.confirm_text, session.get('host_context')) if action else None,
        'timeout_s': action.timeout_s if action else settings.ACTION_TIMEOUT_DEFAULT_S,
        # How long a card may wait for the visitor before the widget gives up
        'confirm_timeout_s': settings.ACTION_CONFIRM_TIMEOUT_S,
    }


async def _dispatch(sid: str, session: dict, call: AgentActionCall, db: Session) -> None:
    server = _server_action(call)
    if server is not None:
        await _ask_for_server_action(sid, session, call, server, db)
        return
    action = _action_of(call, db)
    await sio.emit('action_request', _request_payload(call, action, session), to=sid, namespace=WIDGET_NAMESPACE)


async def _send(sid: str, session: dict, call: AgentActionCall, db: Session) -> None:
    """Send a call to the page, unless its arguments don't fit the action's
    schema: then the page never sees it and the model is told what to fix."""
    server = _server_action(call)
    if server is not None:
        await _ask_for_server_action(sid, session, call, server, db)
        return
    action = _action_of(call, db)
    problem = argument_problem(action.parameters, _call_args(call)) if action else None
    if problem is None:
        await sio.emit('action_request', _request_payload(call, action, session), to=sid, namespace=WIDGET_NAMESPACE)
        return
    logger.info(f"Action {call.action_name} call {call.id} not sent: {problem}")
    await _settle(sid, session, call, ActionCallStatus.ERROR, invalid_args_text(problem),
                  error_code='invalid_arguments', confirmed=None, db=db)


async def start_paused_turn(sid: str, session: dict, paused: PausedTurn,
                            actions: Iterable[AgentAction], db: Session, pause_number: int = 1) -> None:
    """Record the calls of a paused step and send the first one to the page."""
    by_name = {a.name: a for a in actions}
    rows = [
        AgentActionCall(
            organization_id=_uuid(session['org_id']),
            agent_id=_uuid(session['agent_id']),
            action_id=by_name[call.tool_name].id if call.tool_name in by_name else None,
            action_name=call.tool_name or '',
            session_id=_uuid(session['session_id']),
            run_id=paused.run_id,
            tool_call_id=call.tool_call_id,
            seq=index,
            args_hash=args_hash(call.tool_args),
            args_ciphertext=encrypt_value(json.dumps(call.tool_args or {}, default=str)),
        )
        for index, call in enumerate(paused.calls)
    ]
    AgentActionCallRepository(db).record_pending(rows)
    session[PAUSES_KEY] = pause_number
    await sio.save_session(sid, session, namespace=WIDGET_NAMESPACE)
    await _send(sid, session, rows[0], db)


async def replay_open_call(sid: str, session: dict, db: Session) -> None:
    """After a reconnect, send the call the reply is still waiting on again.
    The page caches results by call id, so a call it already ran is not run twice.
    One that is past its time is not asked again: the reply is finished instead."""
    call = AgentActionCallRepository(db).open_call(_uuid(session['session_id']))
    if call is None:
        return
    if _past_deadline(call, db):
        # It needs a model call: don't hold the connection for it
        task = asyncio.create_task(_finish_after_reconnect(sid, session))
        _finishing.add(task)
        task.add_done_callback(_finishing.discard)
        return
    await _dispatch(sid, session, call, db)


async def _finish_after_reconnect(sid: str, session: dict) -> None:
    db = await session_off_loop()
    try:
        await finish_expired_turn(sid, session, db)
    except Exception as e:
        logger.error(f"Could not finish an expired action turn in session {session.get('session_id')}: {e}")
    finally:
        close_session(db)


async def refresh_confirm_text(sid: str, session: dict, previous_context: Optional[dict], db: Session) -> None:
    """Send the open call again when the page's new context changes its confirm
    text. A call replayed on connect goes out before the page sends its context,
    so its card would otherwise keep the text without the page's values."""
    call = AgentActionCallRepository(db).open_call(_uuid(session['session_id']))
    if call is None or call.action_id is None:
        return
    action = AgentActionRepository(db).get(call.agent_id, call.action_id)
    if action is None or not action.confirm_text or action.confirm == ActionConfirmPolicy.NEVER.value:
        return
    if (fill_confirm_text(action.confirm_text, previous_context)
            == fill_confirm_text(action.confirm_text, session.get('host_context'))):
        return
    if not _past_deadline(call, db):
        await sio.emit('action_request', _request_payload(call, action, session), to=sid, namespace=WIDGET_NAMESPACE)


# --- Server-run actions --------------------------------------------------------

def _server_action(call: AgentActionCall) -> Optional[ServerAction]:
    """The extension's action a call names. A declared page action of the same
    name wins: the business wrote that one."""
    if call.action_id is not None:
        return None
    load_extensions()
    return server_actions.get(call.action_name)


def _server_context(session: dict, call: AgentActionCall) -> ServerActionContext:
    customer_id = session.get('customer_id')
    return ServerActionContext(
        organization_id=str(call.organization_id),
        agent_id=str(call.agent_id),
        session_id=str(call.session_id),
        customer_id=str(customer_id) if customer_id else None,
        call_id=str(call.id),
    )


def _prepare(server: ServerAction, ctx: ServerActionContext, args: Dict[str, Any]):
    """Blocking: run off the event loop. A check that breaks refuses."""
    try:
        return server.prepare(ctx, args)
    except Exception as e:
        logger.error(f"Server action {server.name} could not be checked: {e}")
        return Refusal(SERVER_ACTION_UNAVAILABLE)


def _server_payload(call: AgentActionCall, approval: Approval) -> dict:
    return {
        'call_id': str(call.id),
        'name': call.action_name,
        'label': approval.label,
        'decline_label': approval.decline,
        'details': [{'key': key, 'value': value} for key, value in approval.details],
        # The widget only asks; the arguments stay on the server
        'args': {},
        'confirm': ActionConfirmPolicy.ALWAYS.value,
        'timeout_s': settings.ACTION_TIMEOUT_DEFAULT_S,
        'confirm_timeout_s': settings.ACTION_CONFIRM_TIMEOUT_S,
        'runs_on': 'server',
    }


async def _ask_for_server_action(sid: str, session: dict, call: AgentActionCall,
                                 server: ServerAction, db: Session) -> None:
    """Show the visitor the card for a server-run call, or tell the model why
    it can't run (and the visitor is never asked)."""
    prepared = await asyncio.to_thread(_prepare, server, _server_context(session, call), _call_args(call))
    if isinstance(prepared, Approval):
        await sio.emit('action_request', _server_payload(call, prepared), to=sid, namespace=WIDGET_NAMESPACE)
        return
    reason = prepared.reason if isinstance(prepared, Refusal) else SERVER_ACTION_UNAVAILABLE
    logger.info(f"Server action {call.action_name} call {call.id} not offered: {reason}")
    if isinstance(prepared, Refusal) and prepared.show:
        session[SHOW_KEY] = sorted(set(session.get(SHOW_KEY) or []) | {prepared.show})
        await sio.save_session(sid, session, namespace=WIDGET_NAMESPACE)
    text = outcome_block(NOT_OFFERED_TEXT.format(reason=reason))
    await _settle(sid, session, call, ActionCallStatus.ERROR, text,
                  error_code='refused', confirmed=None, db=db)


def _run(server: ServerAction, ctx: ServerActionContext, args: Dict[str, Any]):
    """Blocking: run off the event loop. (status, result for the model, error to show)."""
    try:
        return ActionCallStatus.OK, server.run(ctx, args), None
    except ActionFailed as e:
        return ActionCallStatus.ERROR, None, str(e)[:200] or SERVER_ACTION_UNAVAILABLE
    except Exception as e:
        logger.error(f"Server action {server.name} failed: {e}")
        return ActionCallStatus.ERROR, None, SERVER_ACTION_UNAVAILABLE


def _summary(result: Any) -> Optional[str]:
    summary = result.get('summary') if isinstance(result, dict) else None
    return summary[:140] if isinstance(summary, str) and summary.strip() else None


async def _run_server_action(sid: str, session: dict, call: AgentActionCall,
                             server: ServerAction, db: Session) -> None:
    """The visitor said yes: run it here, exactly once, then carry on as for
    a page's answer."""
    repo = AgentActionCallRepository(db)
    # Only one worker gets past this, however many approvals arrive
    if not repo.claim(call, ActionCallStatus.RUNNING, confirmed=True):
        return
    ctx = _server_context(session, call)
    status, result, error = await asyncio.to_thread(_run, server, ctx, _call_args(call))
    repo.finish(call, status, error_code='failed' if error else None,
                result_ciphertext=encrypt_value(result_text(status, result, error)))
    await sio.emit('action_outcome', {
        'call_id': str(call.id),
        'status': status.value,
        'summary': _summary(result),
        'error': error,
    }, to=sid, namespace=WIDGET_NAMESPACE)
    announce = getattr(server, 'announce', None)
    if status == ActionCallStatus.OK and announce is not None:
        try:
            await announce(ctx, result)
        except Exception as e:
            logger.error(f"Server action {server.name} could not announce its result: {e}")
    await _after_outcome(sid, session, call, status, db)


async def _answer_server_action(sid: str, session: dict, call: AgentActionCall,
                                server: ServerAction, answer: Any, db: Session) -> None:
    """The visitor's answer to a server-run call's card. The page can't report
    a result for it: only a yes (which runs it here), a no, or no answer."""
    if answer == 'approved':
        await _run_server_action(sid, session, call, server, db)
    elif answer in CARD_OUTCOMES:
        status = PAGE_OUTCOMES[answer]
        await _settle(sid, session, call, status, result_text(status),
                      error_code=None, confirmed=False if answer == 'declined' else None, db=db)
    else:
        logger.warning(f"Ignored a '{answer}' answer for server action call {call.id}")


# --- Expiry ------------------------------------------------------------------

def _sent_at(call: AgentActionCall, db: Session) -> datetime:
    """When the page was sent this call. A step's calls are recorded together but
    sent one at a time, each once the one before it has an outcome, so a later
    call's time starts then, not while the visitor was still on an earlier card."""
    sent = _aware(call.created_at)
    if call.seq:
        earlier = [c for c in AgentActionCallRepository(db).batch(call.run_id) if c.seq < call.seq]
        sent = max([sent] + [_aware(c.resolved_at) for c in earlier if c.resolved_at])
    return sent


def _deadline(call: AgentActionCall, action: Optional[AgentAction], sent_at: datetime) -> datetime:
    timeout = action.timeout_s if action else settings.ACTION_TIMEOUT_DEFAULT_S
    seconds = timeout + settings.ACTION_GRACE_S
    if action is None or action.confirm != ActionConfirmPolicy.NEVER.value:
        seconds += settings.ACTION_CONFIRM_TIMEOUT_S
    return sent_at + timedelta(seconds=seconds)


def _past_deadline(call: AgentActionCall, db: Session) -> bool:
    """True once the page has had all its time to answer a call."""
    return datetime.now(timezone.utc) >= _deadline(call, _action_of(call, db), _sent_at(call, db))


def _on_card(call: AgentActionCall, db: Session) -> bool:
    """True while an open call waits on the visitor's confirm card: every
    server-run action, and a page action unless it never asks (one deleted
    since the call was made asks, to be safe), until the visitor approves it
    and the page starts running it."""
    if call.confirmed:
        return False
    if _server_action(call) is not None:
        return True
    action = _action_of(call, db)
    return action is None or action.confirm != ActionConfirmPolicy.NEVER.value


def waiting_on_page(db: Session, session_id: str) -> bool:
    """True while a reply is waiting for the page to answer an action, or for
    the server to finish one the visitor approved. A call past its time no
    longer holds the chat: finish_expired_turn closes its reply."""
    repo = AgentActionCallRepository(db)
    call = repo.open_call(_uuid(session_id))
    if call is not None and not _past_deadline(call, db):
        return True
    running = repo.running_call(_uuid(session_id))
    return running is not None and datetime.now(timezone.utc) < _deadline(running, None, _sent_at(running, db))


async def finish_expired_turn(sid: str, session: dict, db: Session) -> bool:
    """Close a reply whose call the page never answered in time (it went away,
    or the card got no answer), and resume it so the visitor is told what was
    not done. It resumes as the turn's last pause, so it ends in a reply and
    never sends a new call. True when this did; only one worker ever does."""
    repo = AgentActionCallRepository(db)
    call = repo.open_call(_uuid(session['session_id']))
    if call is None or not _past_deadline(call, db):
        return False
    # Most often a card nobody answered: the model must not read that as the app failing
    text = outcome_block(CARD_EXPIRED_TEXT) if _on_card(call, db) else result_text(ActionCallStatus.ABANDONED)
    if not repo.claim(call, ActionCallStatus.ABANDONED, result_ciphertext=encrypt_value(text)):
        return False
    logger.info(f"Abandoned host action call {call.tool_call_id} (run {call.run_id}); finishing its reply")
    await _after_outcome(sid, session, call, ActionCallStatus.ABANDONED, db, final=True)
    return True


async def pass_over_card(sid: str, session: dict, call_id: Any, db: Session, resume: bool = True) -> bool:
    """The visitor wrote a message instead of answering the confirm card of
    the call the reply waits on: it did not run. Close it and, when `resume`
    (the AI answers this chat), finish that reply with no more actions, so the
    new message is answered next instead of waiting behind a card. True when
    this did; only one worker ever does."""
    wanted = _parse_call_id(call_id)
    repo = AgentActionCallRepository(db)
    call = repo.open_call(_uuid(session['session_id'])) if wanted else None
    # Only the card on screen, and never a call the page is already running
    if call is None or call.id != wanted or not _on_card(call, db):
        return False
    text = outcome_block(CARD_PASSED_OVER_TEXT)
    if not repo.claim(call, ActionCallStatus.UNANSWERED, result_ciphertext=encrypt_value(text)):
        return False
    logger.info(f"Host action call {call.tool_call_id} (run {call.run_id}) passed over by a new message")
    if resume:
        await _after_outcome(sid, session, call, ActionCallStatus.UNANSWERED, db, final=True)
    else:
        repo.skip_pending(call.run_id)
    return True


# --- Results and resuming ----------------------------------------------------

def _parse_call_id(value: Any) -> Optional[UUID]:
    if not isinstance(value, str):
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def _first_pending_id(repo: AgentActionCallRepository, run_id: str) -> Optional[UUID]:
    pending = [c for c in repo.batch(run_id) if c.status == ActionCallStatus.PENDING.value]
    return pending[0].id if pending else None


def approve_page_call(session: dict, call_id: Any, db: Session) -> None:
    """The visitor approved a page action's card: the page runs it now, and
    reports how it went (handle_page_result). Anything but the call that was
    sent is ignored."""
    wanted = _parse_call_id(call_id)
    repo = AgentActionCallRepository(db)
    call = repo.open_call(_uuid(session['session_id'])) if wanted else None
    if call is not None and call.id == wanted and _server_action(call) is None:
        repo.mark_confirmed(call)


async def handle_page_result(sid: str, session: dict, data: dict, db: Session) -> None:
    """Take the page's answer for one call; send the next call, or resume the
    reply once the whole step has an outcome."""
    call_id = _parse_call_id(data.get('call_id'))
    answer = data.get('status')
    status = PAGE_OUTCOMES.get(answer)
    if call_id is None or (status is None and answer != 'approved'):
        await sio.emit('error', {'error': 'Invalid action result', 'type': 'validation_error'}, to=sid, namespace=WIDGET_NAMESPACE)
        return

    repo = AgentActionCallRepository(db)
    call = repo.get(call_id, _uuid(session['session_id']))
    # Only the call that was sent may be answered: an answer for a later one
    # (or two at once) would resume the reply early, or twice.
    if call is not None and _first_pending_id(repo, call.run_id) != call.id:
        return
    server = _server_action(call) if call is not None else None
    if server is not None:
        await _answer_server_action(sid, session, call, server, answer, db)
        return
    if status is None:
        # "approved" is only an answer to a server-run call (a page's: approve_page_call)
        return
    error = data.get('error')[:200] if isinstance(data.get('error'), str) else None
    confirmed = data.get('confirmed') if isinstance(data.get('confirmed'), bool) else None
    if call is not None:
        await _settle(sid, session, call, status, result_text(status, data.get('result'), error),
                      error_code=error[:48] if error else None, confirmed=confirmed, db=db)


async def _settle(sid: str, session: dict, call: AgentActionCall, status: ActionCallStatus, text: str,
                  *, error_code: Optional[str], confirmed: Optional[bool], db: Session) -> None:
    """Record one call's outcome, then send the next call or resume the reply
    once the whole step has an outcome."""
    repo = AgentActionCallRepository(db)
    claimed = repo.claim(
        call, status,
        error_code=error_code,
        confirmed=confirmed,
        result_ciphertext=encrypt_value(text),
    )
    if not claimed:
        # Already answered, or given up on: a duplicate or late result.
        return
    await _after_outcome(sid, session, call, status, db)


async def _after_outcome(sid: str, session: dict, call: AgentActionCall, status: ActionCallStatus,
                         db: Session, final: bool = False) -> None:
    """Once a call has its outcome: send the step's next call, or resume the
    reply when every call has one (with no more actions when `final`)."""
    repo = AgentActionCallRepository(db)
    if status == ActionCallStatus.OK:
        # A step can be done by this action succeeding.
        await sync_journey(sid, session, db, actions=[call.action_name])
    else:
        repo.skip_pending(call.run_id)
    batch = repo.batch(call.run_id)
    next_call = next((c for c in batch if c.status == ActionCallStatus.PENDING.value), None)
    if next_call is not None:
        await _send(sid, session, next_call, db)
        return

    results = {c.tool_call_id: decrypt_value(c.result_ciphertext) if c.result_ciphertext else None for c in batch}
    await resume_reply(sid, session, call.run_id, results, db, final=final)


async def resume_reply(sid: str, session: dict, run_id: str, results: Dict[str, Optional[str]], db: Session,
                       final: bool = False) -> None:
    """Continue the paused run with the step's outcomes and deliver the reply.
    Past ACTION_PAUSES_PER_TURN, or when `final`, the model is told to answer
    without more actions. A message that comes in meanwhile waits for all of it
    (wait_for_reply): the call it was waiting on is already closed."""
    with writing_reply(session['session_id']):
        await _continue_run(sid, session, run_id, results, db, final)


async def _continue_run(sid: str, session: dict, run_id: str, results: Dict[str, Optional[str]], db: Session,
                        final: bool) -> None:
    pause_number = int(session.get(PAUSES_KEY) or 1)
    at_limit = final or pause_number >= settings.ACTION_PAUSES_PER_TURN
    if at_limit:
        results = {k: f"{v or ''}\n{ACTIONS_LIMIT_NOTE}".strip() for k, v in results.items()}

    await emit_bot_typing(session['session_id'])
    actions = _actions_for_resume(db, session, run_id)
    agent = None
    try:
        agent = await build_widget_agent(session, actions, step_actions_hint(db, session, actions))
        await _show_refusals(sid, session, agent)
        response = await agent.continue_response(
            run_id, results,
            session_id=session['session_id'],
            org_id=session['org_id'],
            agent_id=session['agent_id'],
            customer_id=session['customer_id'],
        )
    except Exception as e:
        # The actions have their outcomes: the visitor still gets an answer
        logger.error(f"Could not resume host action run {run_id}: {e}")
        await deliver_ai_reply(sid, session, _store_unfinished_reply(session, db, 'host_action_resume_failed'),
                               db, chat_agent=None)
        return
    finally:
        if agent is not None:
            await agent.safe_cleanup_mcp_tools()

    if isinstance(response, PausedTurn):
        if not at_limit:
            await start_paused_turn(sid, session, response, actions, db, pause_number + 1)
            return
        # The model ignored the limit: close its calls and answer for it.
        logger.warning(f"Host action pause limit reached in session {session['session_id']}")
        response = _store_unfinished_reply(session, db, 'host_action_limit')
        agent = None
    await deliver_ai_reply(sid, session, response, db, chat_agent=agent)


async def _show_refusals(sid: str, session: dict, agent: Any) -> None:
    """Boxes refused server actions asked the resumed reply to show (Refusal.show)."""
    shows = session.pop(SHOW_KEY, None)
    if not shows:
        return
    await sio.save_session(sid, session, namespace=WIDGET_NAMESPACE)
    events = getattr(agent, 'turn_events', None)
    if events is not None:
        for kind in shows:
            events.add(kind)


def _actions_for_resume(db: Session, session: dict, run_id: str) -> List[AgentAction]:
    """What the page offers now plus what this run already called. After a
    reconnect the page may not have registered again yet, and the model must
    still have the tools its own earlier calls refer to."""
    called = [c.action_name for c in AgentActionCallRepository(db).batch(run_id)]
    names = set(session.get(OFFERED_KEY) or []) | set(called)
    return AgentActionRepository(db).enabled_by_names(_uuid(session['agent_id']), names)


def _store_unfinished_reply(session: dict, db: Session, reason: str) -> ChatResponse:
    """The reply when the model kept calling actions past the limit, or the run
    couldn't be resumed, stored like any other bot turn."""
    ChatRepository(db).create_message({
        "message": UNFINISHED_REPLY,
        "message_type": "bot",
        "session_id": session['session_id'],
        "organization_id": session['org_id'],
        "agent_id": session['agent_id'],
        "customer_id": session['customer_id'],
        "attributes": {reason: True},
    })
    return ChatResponse(
        message=UNFINISHED_REPLY, transfer_to_human=False, end_chat=False,
        request_rating=False, create_ticket=False,
    )
