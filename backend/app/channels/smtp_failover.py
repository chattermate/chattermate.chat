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

A second SMTP relay for the platform account's mail, so a relay that refuses
(a daily quota, a bad login, an outage) doesn't cost an email.

A config carrying a "fallback" config (platform_smtp_config adds it when
SMTP_FALLBACK_SERVER is set) opens as a FailoverSMTP: the main relay first, the
fallback only when the main one did NOT take the message:
- it couldn't be reached or refused the login, or
- it answered with a refusal (any 4xx/5xx reply to the sender, the data or
  the message), except when every recipient was refused outright (a bad or
  blocked mailbox: the next relay would only bounce it too), or
- the connection failed before the message body started (before the relay
  answered the DATA command with its go-ahead).
A connection lost once the body is on its way is NOT retried: the relay may
already have taken the message, and sending it again could duplicate it.
A relay that rejects every recipient with a permanent 5xx is taken to be
rejecting the mailboxes, so that does not fail over either, even when the cause
is the account (suspended, blocked): only a 4xx or a failure at the sender or
the data step does.
An inbox's own SMTP never has a fallback: a shop's mail is never sent as us
instead.

A main relay that refuses COOLDOWN_AFTER_FAILURES times in a row (a spent
quota refuses every message) is skipped for the config's
"fallback_cooldown_seconds", so each email doesn't pay a refused attempt first.
One message the relay took resets the count, so a single rejected email (spam
content, a blocked address) never diverts the rest.
"""

import copy
import smtplib
import threading
from time import monotonic
from typing import Callable, List, Mapping, Optional, Tuple

from app.core.logger import get_logger

logger = get_logger(__name__)

COOLDOWN_AFTER_FAILURES = 3

Opener = Callable[[dict], smtplib.SMTP]


class _MainRelayHealth:
    """How the main relay has been behaving: a run of refusals puts it in a cooldown."""

    def __init__(self):
        self._lock = threading.Lock()
        self._failures = 0
        self._skip_until = 0.0

    def cooling(self, now: float) -> bool:
        return now < self._skip_until

    def took_a_message(self) -> None:
        with self._lock:
            self._failures = 0
            self._skip_until = 0.0

    def refused(self, cooldown_seconds: float, now: float) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= COOLDOWN_AFTER_FAILURES and cooldown_seconds > 0:
                self._skip_until = now + cooldown_seconds
                logger.warning(
                    f"The main SMTP relay refused {COOLDOWN_AFTER_FAILURES} messages in a row; "
                    f"sending through the fallback for {cooldown_seconds:.0f}s")
                # One more refusal after the cooldown starts the next one
                self._failures = COOLDOWN_AFTER_FAILURES - 1


main_relay_health = _MainRelayHealth()


def not_taken(error: Exception, body_started: bool) -> bool:
    """True when `error` proves the relay did not take the message, so another
    relay can send it without risking a duplicate."""
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return any(code < 500 for code, _ in error.recipients.values())
    if isinstance(error, smtplib.SMTPNotSupportedError):
        return False  # this message needs something no relay was asked for (SMTPUTF8): not the relay's fault
    if isinstance(error, smtplib.SMTPResponseException):
        return True  # the relay answered with a refusal
    if isinstance(error, (smtplib.SMTPException, OSError)):
        return not body_started  # no answer at all: only safe before the body
    return False


def _is_try_later(error: Exception) -> bool:
    """A temporary refusal (4xx): the sender's retry later can still succeed."""
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return all(code < 500 for code, _ in error.recipients.values())
    return isinstance(error, smtplib.SMTPResponseException) and 400 <= error.smtp_code < 500


def _with_headers(message, headers: Optional[Mapping[str, str]]):
    """A copy of `message` carrying `headers` (e.g. a configuration set)."""
    if not headers:
        return message
    message = copy.deepcopy(message)
    for name, value in headers.items():
        del message[name]
        message[name] = value
    return message


def _close_quietly(connection: smtplib.SMTP) -> None:
    try:
        connection.close()
    except Exception:  # already gone
        pass


class FailoverSMTP:
    """Stands in for the smtplib.SMTP session callers use (context manager,
    send_message, noop...), moving to the next relay when one refuses."""

    def __init__(self, relays: List[Tuple[dict, bool]], opener: Opener, cooldown_seconds: float):
        self._relays = relays  # (config, is_main), in the order to try
        self._opener = opener
        self._cooldown_seconds = cooldown_seconds
        self._position = 0
        self._refusals: List[Exception] = []  # what each relay that did not take the message said
        self._connection = self._open_from(0)

    def _open_from(self, start: int) -> smtplib.SMTP:
        """The first relay from `start` on that connects and logs in; when none
        does, the error to report (see _final_error)."""
        for position in range(start, len(self._relays)):
            try:
                connection = self._opener(self._relays[position][0])
            except (OSError, smtplib.SMTPException) as e:
                self._note_refusal(position, e)
                continue
            self._position = position
            return connection
        raise self._final_error()

    def _final_error(self) -> Exception:
        """What to raise when no relay took the message. A temporary (4xx) refusal
        from either relay wins, so the "try later" its callers act on is never
        hidden behind the other relay's permanent one; otherwise the first relay's
        own reply when it gave one, else the last relay's."""
        for error in self._refusals:
            if _is_try_later(error):
                return error
        first = self._refusals[0]
        return first if isinstance(first, smtplib.SMTPResponseException) else self._refusals[-1]

    def _note_refusal(self, position: int, error: Exception) -> None:
        self._refusals.append(error)
        cfg, is_main = self._relays[position]
        if is_main:
            main_relay_health.refused(self._cooldown_seconds, monotonic())
        following = self._relays[position + 1:]
        if following:
            logger.warning(
                f"SMTP relay {cfg['host']} did not take the mail ({error}); trying {following[0][0]['host']}")

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return self._connection.__exit__(*exc_info)

    def __getattr__(self, name):
        # noop, quit, close...: whatever the current session does
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._connection, name)

    def send_message(self, message, *args, **kwargs):
        while True:
            cfg, is_main = self._relays[self._position]
            connection = self._connection
            body_started: List[bool] = []
            connection.data = self._noting_body(connection, body_started)
            try:
                result = connection.send_message(_with_headers(message, cfg.get("headers")), *args, **kwargs)
            except Exception as e:
                if not not_taken(e, bool(body_started)):
                    raise
                self._note_refusal(self._position, e)
                if self._position + 1 >= len(self._relays):
                    raise self._final_error()
                _close_quietly(connection)
                self._connection = self._open_from(self._position + 1)
                continue
            finally:
                connection.__dict__.pop("data", None)
            if is_main:
                main_relay_health.took_a_message()
            self._refusals.clear()
            return result

    @staticmethod
    def _noting_body(connection: smtplib.SMTP, body_started: List[bool]):
        """The session's data() step, noting that the message body is going out:
        once the relay has answered DATA with its 354 go-ahead. Until then a lost
        connection proves the relay never had the message."""
        data = connection.data

        def noting(*args, **kwargs):
            getreply = connection.getreply

            def noting_reply():
                code, text = getreply()
                if code == 354:
                    body_started.append(True)
                return code, text
            connection.getreply = noting_reply
            try:
                return data(*args, **kwargs)
            finally:
                connection.__dict__.pop("getreply", None)
        return noting


def open_failover_smtp(cfg: dict, opener: Opener) -> FailoverSMTP:
    """A session over cfg's relay and its "fallback", in the order they should
    be tried: the main relay first, unless it is cooling down from a run of
    refusals. `opener` opens one relay's config (app.channels.email.open_smtp)."""
    main = ({**cfg, "fallback": None}, True)
    fallback = (cfg["fallback"], False)
    relays = [fallback, main] if main_relay_health.cooling(monotonic()) else [main, fallback]
    return FailoverSMTP(relays, opener, cfg.get("fallback_cooldown_seconds", 0))
