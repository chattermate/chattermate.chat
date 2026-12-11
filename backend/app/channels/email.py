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

import asyncio
import hashlib
import hmac
import json
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr
from typing import ClassVar, List, Optional

from app.channels.base import ChannelAdapter, InboundMessage, SendResult
from app.channels.email_hosting import hosting
from app.channels.email_state import MODE_HOSTED, THREAD_SEPARATOR, address_of, forward_address, inbound_mode
from app.channels.registry import register_adapter
from app.channels.smtp_failover import open_failover_smtp
from app.core.config import settings
from app.core.outbound_policy import pin_outbound_target
from app.core.security import decrypt_api_key
from app.models.channels import ChannelAccount, ChannelConversation, ChannelType
from app.core.logger import get_logger

logger = get_logger(__name__)

# Amazon SES reads the configuration set (bounce and complaint events) from this header
SES_CONFIGURATION_SET_HEADER = "X-SES-CONFIGURATION-SET"
# Ports an inbox's own SMTP server may use: submission over TLS, STARTTLS, and
# the alternative some relays offer. Port 25 is server-to-server.
SMTP_PORTS = (465, 587, 2525)
_SMTP_HOST = re.compile(r"^[A-Za-z0-9.-]{1,253}$")
# Credentials key set on inboxes whose SMTP server must encrypt with a valid
# certificate (every inbox connected from now on)
REQUIRE_TLS_KEY = "smtp_require_tls"


def smtp_config(account: ChannelAccount) -> dict:
    """Resolve the outbound SMTP settings for an inbox, in this order:

    - the inbox's own SMTP credentials: replies come from its own address,
      signed by its own provider
    - its hosted address, when the platform runs one: replies come from that
      address, which customers can answer directly
    - the platform account: From the platform's own address, under the
      inbox's name, with Reply-To the inbox. Never From the inbox's address,
      which the platform can't sign and DMARC would reject.
    """
    creds = account_smtp_credentials(account)
    if creds.get("smtp_host"):
        # A host the shop typed in: open_smtp checks its address before dialling
        return {**inbox_smtp_config(creds, account.external_account_id), "pin": True}
    name = sender_name(account)
    # Only while the inbox receives there: a switch to webhook sends as before
    hosted = forward_address(account) if inbound_mode(account) == MODE_HOSTED else None
    hosted_cfg = hosting().sending_config(account.organization_id, hosted) if hosted and hosting() else None
    if hosted_cfg:
        return {**hosted_cfg, "from_name": name}
    return {**platform_smtp_config(settings.FROM_EMAIL), "from_name": name,
            "reply_to": account.external_account_id}


def _login_refused(account: ChannelAccount, error: Exception) -> bool:
    """Whether the inbox's own mail server turned its login down for good (a
    changed password). The platform relay's login isn't the shop's to fix."""
    return (isinstance(error, smtplib.SMTPAuthenticationError) and error.smtp_code >= 500
            and bool(account_smtp_credentials(account).get("smtp_host")))


def account_smtp_credentials(account: ChannelAccount) -> dict:
    """The inbox's stored SMTP credentials, or {} (none, or unreadable)."""
    if not account.encrypted_credentials:
        return {}
    try:
        return json.loads(decrypt_api_key(account.encrypted_credentials)) or {}
    except Exception as e:
        logger.error(f"Failed to read email SMTP credentials for {account.id}: {e}")
        return {}


def sender_name(account: ChannelAccount) -> Optional[str]:
    """The name replies go out under: the inbox's label, else the
    organization's name. Never an address (an address beside a different
    address reads as phishing), and inboxes are labelled with theirs by default."""
    return inbox_sender_name(account.display_name, getattr(account, "organization", None))


def inbox_sender_name(label: Optional[str], organization) -> Optional[str]:
    """sender_name for an inbox labelled `label` in `organization`, before
    it is saved."""
    for candidate in (label, getattr(organization, "name", None)):
        name = (candidate or "").strip()
        if name and "@" not in name:
            return name
    return None


def set_sender(message: EmailMessage, cfg: dict) -> None:
    """From (with its name), Date, Reply-To and any provider headers for `cfg`."""
    # A display name is the user's text: one line, or the header is refused
    name = " ".join(str(cfg.get("from_name") or "").split())
    message["From"] = formataddr((name, cfg["from_email"])) if name else cfg["from_email"]
    # Mail with no Date of its own looks machine-made to spam filters
    message["Date"] = formatdate(usegmt=True)
    if cfg.get("reply_to"):
        message["Reply-To"] = cfg["reply_to"]
    for header, value in (cfg.get("headers") or {}).items():
        message[header] = value


def sender_message_id(cfg: dict) -> str:
    """A new Message-ID on the sender's own domain. Python's default is the
    machine's host name (a container id on our servers), which spam filters
    count against the mail."""
    domain = parseaddr(cfg["from_email"])[1].rpartition("@")[2]
    return make_msgid(domain=domain or None)


def clean_smtp_host(host: Optional[str]) -> str:
    """A bare SMTP host name, lower-cased. Raises ValueError otherwise."""
    host = (host or "").strip().lower()
    if not _SMTP_HOST.match(host) or "." not in host:
        raise ValueError("Enter your provider's SMTP server, like smtp.example.com.")
    return host


def pinned(cfg: dict) -> dict:
    """The settings with the server's address resolved and checked now, to be
    dialled as it is. Raises OutboundTargetBlocked, or OSError when the name
    doesn't resolve."""
    address = pin_outbound_target(cfg["host"], "SMTP server")
    return {**cfg, "connect_address": address} if address else cfg


def _use_ssl(port: int, use_ssl: Optional[bool]) -> bool:
    """Implicit TLS on 465 unless set explicitly; other ports try STARTTLS."""
    return port == 465 if use_ssl is None else bool(use_ssl)


def inbox_smtp_config(creds: dict, default_from: str) -> dict:
    """Connection settings from an inbox's own SMTP credentials (the stored
    smtp_* keys). `default_from` is used when no from_email was given."""
    port = int(creds.get("smtp_port") or 587)
    return {
        "host": creds["smtp_host"],
        "port": port,
        "username": creds.get("smtp_username"),
        "password": creds.get("smtp_password"),
        "from_email": creds.get("from_email") or default_from,
        "use_ssl": _use_ssl(port, creds.get("smtp_use_ssl")),
        # Inboxes saved before this was recorded keep sending as they did
        "require_tls": bool(creds.get(REQUIRE_TLS_KEY)),
    }


def platform_smtp_config(from_email: str) -> dict:
    """Connection settings for the platform's own account (SMTP_* settings).
    With no SMTP_USERNAME there is no login, which is how local Mailpit runs."""
    port = int(settings.SMTP_PORT)
    cfg = {
        "host": settings.SMTP_SERVER,
        "port": port,
        "username": settings.SMTP_USERNAME,
        "password": settings.SMTP_PASSWORD,
        "from_email": from_email,
        "use_ssl": _use_ssl(port, None),
    }
    if settings.SMTP_FALLBACK_SERVER:
        cfg["fallback"] = fallback_smtp_config(from_email)
        cfg["fallback_cooldown_seconds"] = settings.SMTP_FALLBACK_COOLDOWN_SECONDS
    return cfg


def fallback_smtp_config(from_email: str) -> dict:
    """The second relay for the platform account (SMTP_FALLBACK_* settings): it
    sends the same mail as the same From when the main relay does not take it."""
    port = int(settings.SMTP_FALLBACK_PORT)
    configuration_set = settings.SMTP_FALLBACK_CONFIGURATION_SET
    return {
        "host": settings.SMTP_FALLBACK_SERVER,
        "port": port,
        "username": settings.SMTP_FALLBACK_USERNAME,
        "password": settings.SMTP_FALLBACK_PASSWORD,
        "from_email": from_email,
        "use_ssl": _use_ssl(port, None),
        "require_tls": settings.SMTP_FALLBACK_REQUIRE_TLS,
        "headers": {SES_CONFIGURATION_SET_HEADER: configuration_set} if configuration_set else {},
    }


class _PinnedSMTP(smtplib.SMTP):
    """Dials an address checked beforehand instead of resolving the host name
    again, while TLS still checks the certificate against the host name."""

    def __init__(self, host: str, port: int, address: str, **kwargs):
        self._address = address
        super().__init__(host, port, **kwargs)

    def _get_socket(self, host, port, timeout):
        return super()._get_socket(self._address, port, timeout)


class _PinnedSMTPSSL(_PinnedSMTP, smtplib.SMTP_SSL):
    """The same, over implicit TLS (port 465)."""


def _connect(cfg: dict, context: Optional[ssl.SSLContext]) -> smtplib.SMTP:
    host, port, address = cfg["host"], cfg["port"], cfg.get("connect_address")
    if cfg["use_ssl"]:
        if address:
            return _PinnedSMTPSSL(host, port, address, context=context, timeout=SMTP_TIMEOUT_SECONDS)
        return smtplib.SMTP_SSL(host, port, context=context, timeout=SMTP_TIMEOUT_SECONDS)
    if address:
        return _PinnedSMTP(host, port, address, timeout=SMTP_TIMEOUT_SECONDS)
    return smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT_SECONDS)


def open_smtp(cfg: dict) -> smtplib.SMTP:
    """A connected, logged-in SMTP session for a config built above. With
    `require_tls` set, the server must encrypt with a certificate valid for its
    name, or it is refused rather than sent the password. `connect_address`, when
    set, is the address to dial (one checked as safe), so the name can't be
    re-pointed between the check and the connection; `pin` asks for that check
    here. Raises OutboundTargetBlocked for a host that isn't public. A config
    with a "fallback" opens as a session over both relays (app.channels.smtp_failover),
    each opened, and pinned when asked, on its own."""
    if cfg.get("fallback"):
        return open_failover_smtp(cfg, open_smtp)
    if cfg.get("pin") and not cfg.get("connect_address"):
        cfg = pinned(cfg)
    # Inboxes connected before stay as they were; new sending insists on a valid certificate
    context = ssl.create_default_context() if cfg.get("require_tls") else None
    smtp = _connect(cfg, context)
    try:
        if not cfg["use_ssl"]:
            try:
                smtp.starttls(context=context)
            except smtplib.SMTPNotSupportedError:
                if cfg.get("require_tls"):
                    raise
                logger.warning("SMTP server does not support STARTTLS; sending unencrypted")
        if cfg.get("username"):
            smtp.login(cfg["username"], cfg["password"])
    except BaseException:
        smtp.close()  # a refused login or a bad certificate must not leave the socket open
        raise
    return smtp


def validate_smtp(cfg: dict) -> None:
    """Open + authenticate an SMTP connection to verify per-inbox credentials.
    Raises on failure. Runs in a worker thread (smtplib is blocking)."""
    with open_smtp(cfg) as smtp:
        smtp.noop()

SMTP_TIMEOUT_SECONDS = 20.0
# Carries a forwarding test's token, so the test is recognised however the
# mailbox forwards it (the token is in the subject and body too)
CHECK_HEADER = "X-ChatterMate-Check"
# Reply and forward prefixes mail clients put before a subject, in the
# languages they're most often seen in (Re, Fwd, German AW/WG, Nordic SV/VS,
# Dutch Antw, French TR), with Outlook's counters like "RE[2]:"
_SUBJECT_PREFIX = re.compile(r"^\s*(?:(?:re|fwd?|aw|wg|sv|vs|antw|tr)\s*(?:\[\d+\])?\s*:\s*)+", re.I)
# Longest subject kept as a conversation's title
TITLE_MAX_CHARS = 120
# Message-IDs kept in a reply's References header: the thread's root and its
# latest ones are what mail clients thread by
REFERENCES_KEPT = 10
# Strip quoted history so the agent sees only the new content
_REPLY_MARKERS = (
    re.compile(r"^On .{5,80} wrote:\s*$", re.M),
    re.compile(r"^-{2,}\s*Original Message\s*-{2,}", re.M | re.I),
    re.compile(r"^_{10,}\s*$", re.M),
)


def strip_quoted_reply(text: str) -> str:
    """Cut the email body at the first quoted-history marker."""
    cut = len(text)
    for marker in _REPLY_MARKERS:
        match = marker.search(text)
        if match:
            cut = min(cut, match.start())
    lines = [line for line in text[:cut].splitlines() if not line.startswith(">")]
    stripped = "\n".join(lines).strip()
    # Never lose a message to over-eager stripping — fall back to the raw body
    return stripped or text.strip()


class EmailAdapter(ChannelAdapter):
    """Email as a messaging channel.

    Inbound: an inbound-parse webhook (SendGrid/Brevo-style JSON or form post
    forwarded to /webhooks/email/{account_id}?token=...) or a hosted
    forwarding address. Each thread (a sender and a subject) is its own
    conversation, titled with the subject. Outbound: In-Reply-To/References
    from the last inbound message kept on the conversation, so replies land
    in the customer's thread."""

    channel_type: ClassVar[str] = ChannelType.EMAIL.value

    def one_person_only(self, conversation: ChannelConversation) -> bool:
        """Never: the From address is only what the sender wrote."""
        return False

    async def verify_webhook(self, headers: dict, raw_body: bytes, account: Optional[ChannelAccount]) -> bool:
        # The per-account secret rides on the URL (?token=), checked in the
        # route because generic parse providers can't sign requests.
        return account is not None

    def parse_inbound(self, payload: dict) -> List[InboundMessage]:
        """Normalize a parsed-email payload. Accepts the common field names of
        SendGrid Inbound Parse (from/to/subject/text/headers) and Brevo
        (From/To/Subject/RawTextBody/MessageId). Machine-generated mail
        (autoresponders, bounces) is dropped to prevent reply loops."""
        if self._is_auto_generated(payload):
            return []
        sender = payload.get("from") or payload.get("From") or ""
        if isinstance(sender, dict):  # Brevo: {"Address": ..., "Name": ...}
            sender_name, sender_email = sender.get("Name"), sender.get("Address", "")
        else:
            sender_name, sender_email = parseaddr(str(sender))
        sender_email = (sender_email or "").lower()
        if not sender_email:
            return []

        text = payload.get("text") or payload.get("RawTextBody") or payload.get("body") or ""
        text = strip_quoted_reply(str(text))
        if not text:
            return []

        message_id = str(payload.get("MessageId") or payload.get("message_id")
                         or self._header(payload, "Message-ID") or "")
        subject = str(payload.get("subject") or payload.get("Subject") or "")
        return [build_inbound(
            sender_email, sender_name, subject, text, message_id,
            in_reply_to=self._threading_header(payload, "In-Reply-To"),
            references=self._threading_header(payload, "References"),
            check_token=self._header(payload, CHECK_HEADER) or "",
        )]

    def conversation_state(self, inbound: InboundMessage) -> dict:
        state = {}
        message_id = inbound.profile.get("inbound_message_id")
        if message_id:
            state["last_message_id"] = message_id
            state["references"] = reply_references(inbound.profile.get("references") or "", message_id)
        if inbound.profile.get("subject"):
            state["subject"] = inbound.profile["subject"]
        return state

    def conversation_title(self, inbound: InboundMessage) -> Optional[str]:
        """The email's subject, without reply prefixes: what the team knows
        the thread by."""
        return bare_subject(inbound.profile.get("subject") or "")[:TITLE_MAX_CHARS] or None

    async def send_text(self, account: ChannelAccount, conversation: ChannelConversation, text: str) -> SendResult:
        extra = conversation.extra or {}
        subject = extra.get("subject") or "Re: your message"
        if subject and not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"

        cfg = smtp_config(account)
        message = EmailMessage()
        set_sender(message, cfg)
        message["To"] = customer_address(conversation)
        message["Subject"] = subject
        message["Message-ID"] = sender_message_id(cfg)
        last_inbound_id = extra.get("last_message_id")
        if last_inbound_id:
            message["In-Reply-To"] = last_inbound_id
            message["References"] = extra.get("references") or last_inbound_id
        message.set_content(text)

        try:
            await asyncio.to_thread(self._smtp_send, cfg, message)
            return SendResult(ok=True, external_message_id=message["Message-ID"])
        except Exception as e:
            logger.error(f"Email send failed: {e}")
            return SendResult(ok=False, error=str(e), auth_failed=_login_refused(account, e))

    @staticmethod
    def _smtp_send(cfg: dict, message: EmailMessage) -> None:
        with open_smtp(cfg) as smtp:
            smtp.send_message(message)

    @staticmethod
    def _is_auto_generated(payload: dict) -> bool:
        headers = payload.get("headers")
        text = headers if isinstance(headers, str) else ""
        if isinstance(headers, dict):
            text = "\n".join(f"{k}: {v}" for k, v in headers.items())
        return is_auto_generated(text)

    @classmethod
    def _threading_header(cls, payload: dict, name: str) -> str:
        """In-Reply-To/References, read from the raw headers the provider
        forwards (dict or string, both handled by _header). Also accepts a
        top-level lowercased field for providers that flatten headers onto the
        payload."""
        return payload.get(name.lower()) or cls._header(payload, name) or ""

    @staticmethod
    def _header(payload: dict, name: str) -> Optional[str]:
        headers = payload.get("headers")
        if isinstance(headers, dict):
            return headers.get(name) or headers.get(name.lower())
        if isinstance(headers, str):
            match = re.search(rf"^{name}:\s*(.+)$", headers, re.M | re.I)
            return match.group(1).strip() if match else None
        return None


def build_inbound(sender_email: str, sender_name: Optional[str], subject: str, text: str,
                  message_id: str, in_reply_to: str = "", references: str = "",
                  check_token: str = "") -> InboundMessage:
    """One inbound email as a channel message, however it arrived. Each thread
    (a sender and a subject) is its own conversation, as in the sender's own
    mail client."""
    return InboundMessage(
        external_account_id="",  # resolved from the route the mail came in on
        external_conversation_id=thread_key(sender_email, subject),
        external_user_id=sender_email,
        external_message_id=message_id or
            f"{sender_email}:{hashlib.sha256(text.encode()).hexdigest()[:32]}",
        text=text,
        profile={"name": sender_name or None, "email": sender_email,
                 "subject": subject, "inbound_message_id": message_id,
                 # Threading headers, kept raw — ticket reply matching
                 # reads the Message-IDs we minted back out of them.
                 "in_reply_to": in_reply_to, "references": references,
                 "check_token": check_token},
    )


def bare_subject(subject: str) -> str:
    """A subject without reply and forward prefixes, on one line."""
    return " ".join(_SUBJECT_PREFIX.sub("", subject or "").split())


def thread_subject(subject: str) -> str:
    """A subject as mail clients thread by it: prefixes and case don't count."""
    return bare_subject(subject).lower()


def thread_key(sender_email: str, subject: str) -> str:
    """The conversation key for one email thread: the sender's address, then
    a digest of the thread's subject. A reply ("Re: ...") stays in the thread;
    a new subject starts another conversation."""
    digest = hashlib.sha256(thread_subject(subject).encode()).hexdigest()[:16]
    return f"{sender_email}{THREAD_SEPARATOR}{digest}"


def customer_address(conversation: ChannelConversation) -> str:
    return conversation.external_user_id or address_of(conversation.external_conversation_id)


def reply_references(references: str, message_id: str) -> str:
    """The References for a reply to a message: its own References, then its
    Message-ID (RFC 5322 3.6.4). Long chains keep the root and the latest."""
    ids = [i for i in references.split() if i]
    if message_id not in ids:
        ids.append(message_id)
    if len(ids) > REFERENCES_KEPT:
        ids = [ids[0], *ids[-(REFERENCES_KEPT - 1):]]
    return " ".join(ids)


def is_auto_generated(headers_text: str) -> bool:
    """True for autoresponders/bounces (Auto-Submitted, Precedence bulk,
    X-Auto-Response-Suppress), given the raw header lines — answering those
    creates mail loops."""
    lowered = (headers_text or "").lower()
    if re.search(r"^auto-submitted:\s*(?!no)", lowered, re.M):
        return True
    if re.search(r"^precedence:\s*(bulk|junk|auto_reply|list)", lowered, re.M):
        return True
    if "x-auto-response-suppress:" in lowered:
        return True
    return False


def verify_webhook_token(account: ChannelAccount, token: str) -> bool:
    return bool(token) and hmac.compare_digest(token, account.webhook_secret or "")


register_adapter(EmailAdapter())
