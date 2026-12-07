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
import smtplib
from email.utils import parseaddr
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.channels.accounts import channel_webhook_url, get_org_account_or_404, to_account_out
from app.channels.email import (
    REQUIRE_TLS_KEY, SMTP_PORTS, clean_smtp_host, inbox_smtp_config, validate_smtp,
)
from app.channels.email_control import CheckRateLimited, send_check, start_check
from app.channels.email_hosting import hosting
from app.channels.email_state import (
    FORWARD_ADDRESS, INBOUND_MODE, MODE_HOSTED, MODE_WEBHOOK, forward_address, inbound_mode,
)
from app.core.auth import get_current_organization, require_permissions
from app.core.error_handlers import ClientSafeHTTPException
from app.core.outbound_policy import OutboundTargetBlocked
from app.database import get_db
from app.models.channels import ChannelAccount, ChannelType
from app.models.organization import Organization
from app.models.schemas.channel import (
    ChannelAccountOut, EmailCheckSentOut, EmailConnectRequest, EmailSendingRequest,
    EmailSmtpFields, EmailStatusOut,
)
from app.models.user import User
from app.repositories.channels import ChannelAccountRepository
from app.services.channel_access import check_channel_access
from app.services.channel_agent_defaults import assign_sole_agent
from app.services.channel_limits import check_account_quota
from app.services.email_inbox_status import email_status
from app.core.logger import get_logger

router = APIRouter()
logger = get_logger(__name__)


def _email_account_or_404(db: Session, account_id: UUID, organization: Organization) -> ChannelAccount:
    account = get_org_account_or_404(db, account_id, organization)
    if account.channel_type != ChannelType.EMAIL.value:
        raise HTTPException(status_code=404, detail="Channel account not found")
    return account


async def _build_smtp_credentials(fields: EmailSmtpFields, address: str) -> dict:
    """Assemble (and validate) per-inbox SMTP credentials, or {} to use the
    hosted or platform sending. Raises HTTPException on invalid/unreachable SMTP."""
    if not fields.smtp_host:
        return {}
    if not (fields.smtp_username and fields.smtp_password):
        raise HTTPException(status_code=400,
                            detail="SMTP username and password are required when an SMTP host is set")
    port = fields.smtp_port or 587
    if port not in SMTP_PORTS:
        raise HTTPException(status_code=400, detail="Use SMTP port 465, 587 or 2525.")
    try:
        host = clean_smtp_host(fields.smtp_host)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    creds = {
        "smtp_host": host,
        "smtp_port": port,
        "smtp_username": fields.smtp_username,
        "smtp_password": fields.smtp_password,
        "from_email": (fields.from_email or address).lower(),
        "smtp_use_ssl": fields.smtp_use_ssl,
        REQUIRE_TLS_KEY: True,
    }
    cfg = {**inbox_smtp_config(creds, address), "pin": True}
    try:
        await asyncio.to_thread(validate_smtp, cfg)
    except OutboundTargetBlocked:
        raise HTTPException(status_code=400, detail="That SMTP server isn't a public address.")
    except smtplib.SMTPAuthenticationError as e:
        raise HTTPException(status_code=400, detail=_auth_error_detail(cfg["host"], e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not connect to SMTP server: {e}")
    return creds


def _auth_error_detail(host: str, exc: Exception) -> str:
    """Friendlier message for an SMTP login rejection — Gmail in particular
    needs an App Password, not the account password."""
    host = (host or "").lower()
    if "gmail" in host or "google" in host:
        return ("Gmail rejected the login. Gmail requires a 16-character App Password "
                "(not your normal account password), and 2-Step Verification must be "
                "enabled — create one at myaccount.google.com/apppasswords, then paste "
                "it here with the spaces removed.")
    return f"SMTP authentication failed — check the username and password ({exc})"


def _inbound_mode(requested: str | None, existing: ChannelAccount | None) -> str:
    """The requested mode; else the inbox's current one when reconnecting;
    else hosted where the server runs it."""
    if requested:
        mode = requested
    elif existing is not None:
        mode = inbound_mode(existing)
    else:
        mode = MODE_HOSTED if hosting() else MODE_WEBHOOK
    if mode == MODE_HOSTED and hosting() is None:
        raise HTTPException(status_code=400, detail="This server has no forwarding address. Use the webhook instead.")
    return mode


def _ensure_forward_address(db: Session, account: ChannelAccount) -> None:
    """Give a hosted inbox its forwarding address, once."""
    if forward_address(account):
        return
    address = hosting().allocate(db, account.organization_id, account.id, account.external_account_id)
    ChannelAccountRepository(db).update_settings(account, {FORWARD_ADDRESS: address})


@router.post("", response_model=ChannelAccountOut)
async def connect_email(
    request: EmailConnectRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Connect a support inbox. Mail reaches it through a forwarding address
    (hosted mode, shown in `email.forward_address`) or an inbound-parse
    webhook (`webhook_url`). Replies use the inbox's own SMTP when provided,
    else the hosted address, else the platform's. The address is the
    organization's once a forwarding test comes back."""
    _, address = parseaddr(request.inbound_address)
    address = (address or "").lower()
    if "@" not in address:
        raise HTTPException(status_code=400, detail="Enter a valid email address")
    repo = ChannelAccountRepository(db)
    proven = repo.get_by_external_id(ChannelType.EMAIL.value, address)
    if proven is not None and proven.organization_id != organization.id:
        raise HTTPException(status_code=409, detail="This address is already connected to another organization")
    account = repo.get_org_account(organization.id, ChannelType.EMAIL.value, address)
    mode = _inbound_mode(request.inbound_mode, account)

    credentials = await _build_smtp_credentials(request, address)
    if account is not None:
        # Only overwrite SMTP creds when new ones were supplied — reconnecting
        # to update the agent/webhook must not silently wipe stored SMTP.
        if credentials:
            repo.update_credentials(account, credentials)
        repo.update_settings(account, {INBOUND_MODE: mode})
        account = repo.set_active(account, True)
    else:
        check_channel_access(db, organization.id)
        check_account_quota(db, organization.id, ChannelType.EMAIL.value)
        account = repo.create_account(
            organization_id=organization.id,
            channel_type=ChannelType.EMAIL.value,
            external_account_id=address,
            credentials=credentials,  # {} => hosted/platform sending
            display_name=request.display_name or address,
            settings={INBOUND_MODE: mode},
            address_verified=False,
        )
    if mode == MODE_HOSTED:
        _ensure_forward_address(db, account)
    assign_sole_agent(db, account)
    return to_account_out(db, account)


@router.get("/{account_id}/status", response_model=EmailStatusOut)
async def get_email_status(
    account_id: UUID,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Whether mail reaches the inbox, how to forward it, and how replies go out."""
    account = _email_account_or_404(db, account_id, organization)
    return email_status(account, channel_webhook_url(account))


@router.post("/{account_id}/check", response_model=EmailCheckSentOut)
async def send_email_check(
    account_id: UUID,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Email the support address a one-time test. When forwarding works it
    comes back within a minute or two and the inbox shows as receiving."""
    account = _email_account_or_404(db, account_id, organization)
    try:
        token, expires_at = start_check(db, account)
    except CheckRateLimited:
        raise HTTPException(status_code=429, detail="Too many tests this hour. Try again later.")
    try:
        await send_check(account.external_account_id, token)
    except Exception as e:
        logger.error(f"Forwarding test to {account.id} failed to send: {e}")
        raise ClientSafeHTTPException(status_code=502, detail="We couldn't send the test email. Try again in a minute.")
    return EmailCheckSentOut(sent_to=account.external_account_id, expires_at=expires_at)


@router.put("/{account_id}/sending", response_model=ChannelAccountOut)
async def set_email_sending(
    account_id: UUID,
    request: EmailSendingRequest,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Send replies through the inbox's own SMTP server (checked by logging
    in before saving), or the default: the hosted address, else the platform's."""
    account = _email_account_or_404(db, account_id, organization)
    credentials = {}
    if request.mode == "smtp":
        if not request.smtp_host:
            raise HTTPException(status_code=400, detail="Enter your SMTP server.")
        credentials = await _build_smtp_credentials(request, account.external_account_id)
    ChannelAccountRepository(db).update_credentials(account, credentials)
    return to_account_out(db, account)


@router.get("/{account_id}/webhook-url")
async def get_email_webhook_url(
    account_id: UUID,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    """Re-show the inbound webhook URL for an existing email account."""
    account = _email_account_or_404(db, account_id, organization)
    return {"webhook_url": channel_webhook_url(account)}


@router.delete("/{account_id}")
async def disconnect_email(
    account_id: UUID,
    current_user: User = Depends(require_permissions("manage_organization")),
    organization: Organization = Depends(get_current_organization),
    db: Session = Depends(get_db),
):
    account = _email_account_or_404(db, account_id, organization)
    # Retired in the same transaction as the delete: a failed delete rolls it
    # back, so the inbox never stays connected with its address gone
    if forward_address(account) and hosting():
        hosting().release(db, account.id)
    if not ChannelAccountRepository(db).delete(account):
        raise ClientSafeHTTPException(status_code=500, detail="We couldn't disconnect the inbox. Try again.")
    return {"status": "disconnected"}
