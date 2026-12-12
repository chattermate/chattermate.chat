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
"""

import json
import secrets
from datetime import datetime, timezone
from typing import Iterable, Optional, List
from uuid import UUID

from sqlalchemy import and_, or_, text
from sqlalchemy.orm import Session

from app.channels.base import SendResult
from app.channels.whatsapp_send_problems import SendProblem
from app.models.channels import ChannelAccount, ChannelConversation, ChannelType
from app.models.session_to_agent import SessionToAgent, SessionStatus
from app.core.security import decrypt_credentials, encrypt_api_key
from app.core.logger import get_logger

logger = get_logger(__name__)

# settings key set while the platform rejects the account's credentials:
# {"error": <platform message>, "at": <ISO time>}. Absent means healthy.
AUTH_FAILURE_SETTING = "auth_failure"
# settings key set while the platform will not let a connected account send
# (WhatsApp: Meta refused to register the number, or its account is blocked):
# SendProblem.to_setting() plus "at" (first seen) and "checked_at" (last
# diagnosed), both ISO times
SEND_PROBLEM_SETTING = "send_problem"
# settings key with what Meta last said about a WhatsApp number (test number,
# display name review, quality, limits): its Graph fields plus "checked_at"
NUMBER_STATUS_SETTING = "number_status"
# settings key naming the person who connected a Meta account through our app's
# login: {"user_id": <their id for our app>, "at": <login time, Unix seconds>}.
# Absent when the connection isn't tied to one person (a pasted token, a
# business's own token)
META_LOGIN_SETTING = "meta_login"
# settings key on a WhatsApp number whose owner also keeps it in the WhatsApp
# Business app. It is signed in there, so we never register it ourselves...
PHONE_APP_SETTING = "phone_app"
# ...until WhatsApp ended that link, then
PHONE_APP_ENDED = "ended_at"


class ChannelAccountRepository:
    """CRUD for connected channel accounts. Credentials are always stored
    Fernet-encrypted; use get_credentials()/create_account() so plaintext
    secrets never touch the table."""

    def __init__(self, db: Session):
        self.db = db

    def create_account(
        self,
        organization_id: UUID,
        channel_type: str,
        external_account_id: str,
        credentials: dict,
        display_name: Optional[str] = None,
        settings: Optional[dict] = None,
        address_verified: bool = True,
    ) -> ChannelAccount:
        try:
            account = ChannelAccount(
                organization_id=organization_id,
                channel_type=channel_type,
                external_account_id=external_account_id,
                display_name=display_name,
                encrypted_credentials=encrypt_api_key(json.dumps(credentials)),
                webhook_secret=secrets.token_urlsafe(32),
                settings=settings or {},
                address_verified=address_verified,
            )
            self.db.add(account)
            self.db.commit()
            self.db.refresh(account)
            logger.info(f"Created {channel_type} channel account for org {organization_id}")
            return account
        except Exception as e:
            logger.error(f"Error creating channel account: {str(e)}")
            self.db.rollback()
            raise

    def get_by_id(self, account_id: UUID) -> Optional[ChannelAccount]:
        try:
            if isinstance(account_id, str):
                account_id = UUID(account_id)
            return self.db.query(ChannelAccount).filter(
                ChannelAccount.id == account_id
            ).first()
        except Exception as e:
            logger.error(f"Error getting channel account: {str(e)}")
            return None

    def get_by_external_id(self, channel_type: str, external_account_id: str) -> Optional[ChannelAccount]:
        """Resolve the account a webhook payload belongs to: the proven one
        (only an email inbox can be unproven, and only one row is proven)."""
        try:
            return self.db.query(ChannelAccount).filter(
                ChannelAccount.channel_type == channel_type,
                ChannelAccount.external_account_id == external_account_id,
                ChannelAccount.address_verified.is_(True),
            ).first()
        except Exception as e:
            logger.error(f"Error getting channel account by external id: {str(e)}")
            return None

    def get_org_account(self, organization_id: UUID, channel_type: str,
                        external_account_id: str) -> Optional[ChannelAccount]:
        """The organization's own row for an external account, proven or not."""
        return self.db.query(ChannelAccount).filter(
            ChannelAccount.organization_id == organization_id,
            ChannelAccount.channel_type == channel_type,
            ChannelAccount.external_account_id == external_account_id,
        ).first()

    def list_connected_by(self, channel_type: str, meta_user_id: str) -> List[ChannelAccount]:
        """Active accounts, in every organization, that this person connected
        through our Meta app's login. The id Meta names them by is the one
        saved at login or, for Instagram, may be the account's own."""
        login_id = ChannelAccount.settings[(META_LOGIN_SETTING, "user_id")].as_string()
        connected = login_id == meta_user_id
        if channel_type == ChannelType.INSTAGRAM.value:
            connected = or_(connected, and_(login_id.isnot(None),
                                            ChannelAccount.external_account_id == meta_user_id))
        return self.db.query(ChannelAccount).filter(
            ChannelAccount.channel_type == channel_type,
            ChannelAccount.is_active.is_(True),
            connected,
        ).all()

    def set_meta_login(self, account: ChannelAccount, login: Optional[dict]) -> None:
        """Remember who connected the account, or forget them (None)."""
        if login:
            self.update_settings(account, {META_LOGIN_SETTING: login})
        elif meta_login(account):
            self.update_settings(account, {}, remove=(META_LOGIN_SETTING,))

    def lock_org_channel(self, organization_id: UUID, channel_type: str) -> None:
        """Hold the org's accounts of one channel still until the caller
        commits, so two connects at the same moment count one after the other.
        A transaction-level lock: it ends with the commit that saves the new
        account, or with the rollback when the request fails."""
        if self.db.get_bind().dialect.name == "postgresql":
            self.db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"channel_accounts:{organization_id}:{channel_type}"},
            )

    def list_by_org(self, organization_id: UUID, channel_type: Optional[str] = None) -> List[ChannelAccount]:
        try:
            query = self.db.query(ChannelAccount).filter(
                ChannelAccount.organization_id == organization_id
            )
            if channel_type:
                query = query.filter(ChannelAccount.channel_type == channel_type)
            return query.order_by(ChannelAccount.created_at).all()
        except Exception as e:
            logger.error(f"Error listing channel accounts: {str(e)}")
            return []

    def get_credentials(self, account: ChannelAccount) -> dict:
        """Decrypt an account's credential blob."""
        return decrypt_credentials(account.encrypted_credentials)

    def update_settings(self, account: ChannelAccount, updates: dict,
                        remove: Iterable[str] = ()) -> ChannelAccount:
        """Merge non-secret settings into the account (and drop `remove`). The
        row is locked and read afresh first, so two updates at once (mail
        arriving while a test is sent) both land."""
        try:
            current = (self.db.query(ChannelAccount.settings)
                       .filter(ChannelAccount.id == account.id).with_for_update().scalar())
            merged = {**(current or {}), **updates}
            for key in remove:
                merged.pop(key, None)
            account.settings = merged
            self.db.commit()
            self.db.refresh(account)
            return account
        except Exception as e:
            logger.error(f"Error updating channel account settings: {str(e)}")
            self.db.rollback()
            raise

    def update_credentials(self, account: ChannelAccount, credentials: dict) -> ChannelAccount:
        try:
            account.encrypted_credentials = encrypt_api_key(json.dumps(credentials))
            # New credentials are a fresh chance; the next send proves them
            account.settings = _without_auth_failure(account.settings)
            self.db.commit()
            self.db.refresh(account)
            return account
        except Exception as e:
            logger.error(f"Error updating channel account credentials: {str(e)}")
            self.db.rollback()
            raise

    def track_send_result(self, account: ChannelAccount, result: SendResult) -> bool:
        """Keep the account's needs-reconnect flag in step with what the
        platform just said about its credentials. Returns True when this send
        is the first to find them refused (record_auth_failure)."""
        if result.auth_failed:
            return self.record_auth_failure(account, result.error)
        if result.ok:
            self.clear_auth_failure(account)
        return False

    def set_send_problem(self, account: ChannelAccount, problem: Optional[SendProblem]) -> bool:
        """Record why the platform will not let the account send, or clear an
        earlier problem when `problem` is None. Returns True when the account
        had no problem before: the moment worth telling the business about."""
        stored = (account.settings or {}).get(SEND_PROBLEM_SETTING)
        if problem is None:
            if stored:
                self._update_settings_quietly(account, {}, remove=(SEND_PROBLEM_SETTING,))
            return False
        now = datetime.now(timezone.utc).isoformat()
        first_seen = stored.get("at") if isinstance(stored, dict) else None
        saved = self._update_settings_quietly(account, {SEND_PROBLEM_SETTING: {
            **problem.to_setting(), "at": first_seen or now, "checked_at": now}})
        return saved and not stored

    def set_number_status(self, account: ChannelAccount, fields: dict) -> bool:
        """Keep the number's latest Graph fields (whatsapp_number_status)."""
        return self._update_settings_quietly(account, {NUMBER_STATUS_SETTING: {
            **fields, "checked_at": datetime.now(timezone.utc).isoformat()}})

    def record_auth_failure(self, account: ChannelAccount, error: Optional[str]) -> bool:
        """Mark the account as needing reconnection after the platform refused
        its credentials. Keeps the first failure's time so the UI can say since
        when. Returns True when the account was fine before: the moment worth
        telling the business about."""
        refused = account.encrypted_credentials
        if needs_reconnect(account) or not self._lock_afresh(account):
            return False
        if needs_reconnect(account) or account.encrypted_credentials != refused:
            # Another reply recorded it first, or the account was reconnected
            # while this send was out: let the row go
            self.db.commit()
            return False
        logger.warning(f"{account.channel_type} account {account.id} needs reconnecting: {error}")
        return self._update_settings_quietly(account, {AUTH_FAILURE_SETTING: {
            "error": error, "at": datetime.now(timezone.utc).isoformat()}})

    def _lock_afresh(self, account: ChannelAccount) -> bool:
        """Hold the account's row and read it again, so of several replies
        failing at once only one sees it still healthy."""
        try:
            self.db.refresh(account, with_for_update=True)
            return True
        except Exception as e:
            logger.warning(f"Could not lock {account.channel_type} account: {e}")
            self.db.rollback()
            return False

    def clear_auth_failure(self, account: ChannelAccount) -> None:
        """A send went through, so the credentials work again."""
        if needs_reconnect(account):
            self._update_settings_quietly(account, {}, remove=(AUTH_FAILURE_SETTING,))

    def _update_settings_quietly(self, account: ChannelAccount, updates: dict,
                                 remove: Iterable[str] = ()) -> bool:
        # Bookkeeping beside a send or a connect: failing to record it must not
        # fail what it describes. Returns whether it was recorded.
        try:
            self.update_settings(account, updates, remove=remove)
            return True
        except Exception as e:
            logger.warning(f"Could not update settings of {account.channel_type} account {account.id}: {e}")
            return False

    def set_active(self, account: ChannelAccount, is_active: bool) -> ChannelAccount:
        try:
            account.is_active = is_active
            self.db.commit()
            self.db.refresh(account)
            return account
        except Exception as e:
            logger.error(f"Error updating channel account state: {str(e)}")
            self.db.rollback()
            raise

    def _close_open_sessions(self, account: ChannelAccount) -> None:
        """Close the sessions belonging to this account's conversations.

        Deleting the account cascade-deletes its channel_conversations, but the
        sessions they point at are not owned by the account and would survive as
        open-but-unreachable: an agent could take one over while the customer's
        next message — finding no conversation — starts a fresh thread that the
        AI answers. Closing them first keeps the two from diverging.
        """
        session_ids = [
            row.session_id
            for row in self.db.query(ChannelConversation.session_id)
            .filter(ChannelConversation.channel_account_id == account.id)
            .all()
        ]
        if not session_ids:
            return
        closed = (
            self.db.query(SessionToAgent)
            .filter(
                SessionToAgent.session_id.in_(session_ids),
                SessionToAgent.status != SessionStatus.CLOSED,
            )
            .update({SessionToAgent.status: SessionStatus.CLOSED},
                    synchronize_session=False)
        )
        if closed:
            logger.info(f"Closed {closed} open session(s) for disconnected "
                        f"{account.channel_type} account {account.id}")

    def delete(self, account: ChannelAccount) -> bool:
        try:
            self._close_open_sessions(account)
            self.db.delete(account)
            self.db.commit()
            return True
        except Exception as e:
            logger.error(f"Error deleting channel account: {str(e)}")
            self.db.rollback()
            return False


def needs_reconnect(account: ChannelAccount) -> bool:
    return bool((account.settings or {}).get(AUTH_FAILURE_SETTING))


def is_on_phone_app(account: ChannelAccount) -> bool:
    return PHONE_APP_SETTING in (account.settings or {})


def is_signed_in_on_phone(account: ChannelAccount) -> bool:
    """Whether registering the number would sign the owner's app out."""
    setting = (account.settings or {}).get(PHONE_APP_SETTING)
    return setting is not None and not setting.get(PHONE_APP_ENDED)


def meta_login(account: ChannelAccount) -> Optional[dict]:
    """Who connected the account through our Meta app's login, if known."""
    return (account.settings or {}).get(META_LOGIN_SETTING)


def send_problem(account: ChannelAccount) -> Optional[str]:
    """The platform's reason the account cannot send, if it cannot."""
    problem = send_problem_record(account)
    return problem.error if problem else None


def send_problem_record(account: ChannelAccount) -> Optional[SendProblem]:
    """The stored problem stopping the account sending, if any."""
    return SendProblem.from_setting((account.settings or {}).get(SEND_PROBLEM_SETTING))


def send_problem_checked_at(account: ChannelAccount) -> Optional[datetime]:
    """When the stored problem was last diagnosed (older rows: first seen)."""
    stored = (account.settings or {}).get(SEND_PROBLEM_SETTING)
    if not isinstance(stored, dict):
        return None
    try:
        return datetime.fromisoformat(stored.get("checked_at") or stored.get("at"))
    except (TypeError, ValueError):
        return None


def _without_auth_failure(settings: Optional[dict]) -> dict:
    # A new dict, not an in-place pop: the JSON column only notices reassignment
    return {k: v for k, v in (settings or {}).items() if k != AUTH_FAILURE_SETTING}


def number_status_fields(account: ChannelAccount) -> Optional[dict]:
    """The number's last-read Graph fields, with "checked_at"; None if never read."""
    stored = (account.settings or {}).get(NUMBER_STATUS_SETTING)
    return stored if isinstance(stored, dict) else None
