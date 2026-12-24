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

Respond.io contacts as ChatterMate customers.

A contact is stored the way a channel would have stored them, so their next
message finds them rather than making a second person:

- with a phone number, by the number (normalized E.164), which is how every
  WhatsApp and SMS message is matched; the stand-in email is the one the
  WhatsApp channel itself would have made;
- with an email, by the email (lower case), as the email channel does;
- with neither, by a stand-in email made from the Respond.io contact id, so
  running the import again finds them, though no channel will.

A contact already here (same number or email) is matched, not copied: only
what is missing is filled in (a name, a phone), and the Respond.io details
are added beside the ones it has.
"""

from typing import Dict, Iterable, Optional
from uuid import UUID

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.repositories.customer import CustomerRepository
from app.utils.customer_names import is_placeholder_name
from app.utils.phone import normalize_msisdn, normalize_phone
from scripts.respondio_import.records import ContactRecord
from scripts.respondio_import.report import Tally

# meta_data key holding the contact's Respond.io id (shown to the team too)
CONTACT_ID_KEY = "Respond.io contact ID"
CHANNELS_KEY = "Respond.io channels"
# The channel whose stand-in email a phone-only contact gets: the one a
# WhatsApp message from that number would have made
PHONE_STAND_IN_CHANNEL = "whatsapp"

CREATED = "created"
MATCHED = "matched"
UNUSABLE_PHONE = "with a phone that isn't a full international number (kept in details)"


def stand_in_email(record: ContactRecord, phone: Optional[str]) -> Optional[str]:
    """The email a contact without one is kept under, or None with nothing to key on."""
    if phone:
        return f"{phone.lstrip('+')}@{PHONE_STAND_IN_CHANNEL}.channel"
    if record.contact_id:
        return f"respondio-{record.contact_id}@noemail.com"
    return None


def contact_phone(value: str, digits_are_international: bool = False) -> Optional[str]:
    """The contact's number in E.164, or None.

    Only a number written with its country code ('+34…' or '0034…') is
    trusted: bare digits are often a national number ('612345678' is
    Spanish, but '+612345678' is Australian), and guessing would hand one
    person's history to another. digits_are_international says the file
    writes every number with its code but without the '+'."""
    value = (value or "").strip()
    if value.startswith("00") or digits_are_international:
        return normalize_msisdn(value)
    return normalize_phone(value)


def _email(value: str) -> Optional[str]:
    value = value.strip().lower()
    return value if "@" in value and " " not in value and len(value) <= 254 else None


def _details(record: ContactRecord) -> Dict[str, str]:
    details = dict(record.details)
    if record.contact_id:
        details[CONTACT_ID_KEY] = record.contact_id
    if record.channels:
        details[CHANNELS_KEY] = ", ".join(record.channels)
    return details


class ContactImporter:
    """Imports contacts one at a time, in the caller's transaction, and
    remembers which customer each Respond.io contact id became."""

    def __init__(self, db: Session, organization_id: UUID, tally: Tally,
                 digits_are_international: bool = False):
        self.db = db
        self.digits_are_international = digits_are_international
        self.organization_id = organization_id
        self.repo = CustomerRepository(db)
        self.tally = tally
        self.customer_by_contact: Dict[str, UUID] = {}

    def import_all(self, records: Iterable[Optional[ContactRecord]], commit_every: int, commit) -> None:
        pending = 0
        for record in records:
            if record is None:
                continue
            self.import_one(record)
            pending += 1
            if pending >= commit_every:
                commit()
                pending = 0
        commit()

    def import_one(self, record: ContactRecord) -> Optional[Customer]:
        if record.contact_id and record.contact_id in self.customer_by_contact:
            self.tally.skip("the same contact ID appears twice in the file", record.row)
            return None
        phone = contact_phone(record.phone, self.digits_are_international) if record.phone else None
        if record.phone and not phone:
            self.tally.add(UNUSABLE_PHONE)
            record.details.setdefault("Phone (as exported)", record.phone)
        email = _email(record.email) if record.email else None
        if record.email and not email:
            record.details.setdefault("Email (as exported)", record.email)
        key_email = email or stand_in_email(record, phone)
        if key_email is None:
            self.tally.skip("no phone, email or contact ID to know them by", record.row)
            return None

        customer = self._existing(phone, key_email)
        if customer is None:
            customer = self._create(record, key_email, phone)
            self.tally.add(CREATED)
        else:
            self._fill_in(customer, record, phone)
            self.tally.add(MATCHED)
        if record.contact_id:
            self.customer_by_contact[record.contact_id] = customer.id
        return customer

    def _existing(self, phone: Optional[str], email: str) -> Optional[Customer]:
        """Phone first, then email: the order a channel message is matched in."""
        found = self.repo.get_customer_by_phone(phone, self.organization_id) if phone else None
        return found or self._by_email(email)

    def _by_email(self, email: str) -> Optional[Customer]:
        """The customer with this email in any case (widget and token customers
        keep the case they were given), the exact spelling first. A row merged
        away still holds its email, so it stands for the customer it was merged
        into, the one People shows."""
        found = self.db.query(Customer).filter(
            Customer.organization_id == self.organization_id,
            func.lower(Customer.email) == email.lower(),
        ).order_by(
            case((Customer.merged_into_customer_id.is_(None), 0), else_=1),
            case((Customer.email == email, 0), else_=1),
        ).first()
        return self.repo.resolve_merged(found.id) if found is not None and found.merged_into_customer_id else found

    def _create(self, record: ContactRecord, email: str, phone: Optional[str]) -> Customer:
        customer = Customer(
            email=email,
            full_name=record.full_name or None,
            phone=phone,
            meta_data=_details(record) or None,
            organization_id=self.organization_id,
        )
        if record.created_at is not None:
            customer.created_at = record.created_at
        self.db.add(customer)
        # Seen by the lookups of the rows after it, in this same transaction
        self.db.flush()
        return customer

    def _fill_in(self, customer: Customer, record: ContactRecord, phone: Optional[str]) -> None:
        if record.full_name and is_placeholder_name(customer.full_name):
            customer.full_name = record.full_name
        if phone:
            self.repo.set_phone_if_absent(customer, phone)
        details = _details(record)
        merged = {**(customer.meta_data or {}), **details}
        if merged != (customer.meta_data or {}):
            customer.meta_data = merged
        self.db.flush()
