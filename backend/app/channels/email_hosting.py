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

Extension point for a hosted email address: an address on a mail domain the
platform runs, which a shop forwards its support mailbox to. Without an
installed extension there is none, and inboxes connect by inbound webhook.

An extension registers one EmailHosting. Its hooks take plain ids, never ORM
objects; inbound mail it receives goes through app.channels.email_inbound.
"""

from typing import Optional, Protocol
from uuid import UUID

from sqlalchemy.orm import Session


class EmailHosting(Protocol):
    def allocate(self, db: Session, organization_id: UUID, account_id: UUID, label: str) -> str:
        """A new forwarding address for the inbox, saved; `label` (the
        support address) may shape its readable part."""

    def release(self, db: Session, account_id: UUID) -> None:
        """Retire the inbox's address: mail to it is dropped from now on.
        Leaves the commit to the caller, which deletes the inbox in the same
        transaction."""

    def sending_config(self, organization_id: UUID, from_email: str) -> Optional[dict]:
        """SMTP settings that send as `from_email` (a hosted address), in the
        shape of app.channels.email.inbox_smtp_config, or None when sending
        isn't set up."""


_hosting: Optional[EmailHosting] = None


def register(hosting: EmailHosting) -> None:
    global _hosting
    _hosting = hosting


def hosting() -> Optional[EmailHosting]:
    return _hosting
