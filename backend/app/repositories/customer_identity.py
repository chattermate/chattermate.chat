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

from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.core.logger import get_logger
from app.models.customer import Customer

if TYPE_CHECKING:
    from app.repositories.customer import CustomerRepository

logger = get_logger(__name__)

# Two requests can sign the same person in at once (two tabs opening the chat).
# The one that loses the insert looks again and finds the other's row.
ATTEMPTS = 2


def identify_customer(
    repo: CustomerRepository,
    organization_id: UUID,
    email: Optional[str] = None,
    external_id: Optional[str] = None,
    full_name: Optional[str] = None,
    meta_data: Optional[dict] = None,
) -> Customer:
    """Find or create the customer an embedding app has just named, and record
    that the identity came from a system that already knew who they were.

    The app names them by `external_id`, their id in its own system, by email,
    or both:

    - The id decides. Its customer is the same person whatever the email says,
      and takes the new email if nobody else has it.
    - An id we haven't seen goes to the customer with that email, unless that
      one has an id of its own: then these are two people, and the email stays
      with the first.

    `is_authenticated` is what separates these people from leads the agent
    captured: they are the business's own signed-in users, so the People and
    lead views filter them out. It is set on creation and backfilled on an
    existing row, because the same person may first have arrived anonymously.

    A supplied name replaces a stale one, and supplied meta_data is merged
    (existing keys not named in this call are kept).
    """
    email = (email or "").strip()
    if not email and not external_id:
        raise ValueError("identify() needs an email or an external_id")
    try:
        customer = _sign_in(repo, organization_id, email, external_id, full_name, meta_data)
        # Only when it would actually change something: this runs on every
        # token request, and an unconditional merge writes a row per request
        # to store what is already there.
        if meta_data and {**(customer.meta_data or {}), **meta_data} != (customer.meta_data or {}):
            customer = repo.update_meta_data(customer.id, meta_data) or customer
        return customer
    except Exception as e:
        logger.error(f"Error identifying customer: {type(e).__name__}")
        repo.db.rollback()
        raise


def _sign_in(repo, organization_id, email, external_id, full_name, meta_data) -> Customer:
    for attempt in range(ATTEMPTS):
        customer = _find(repo, organization_id, email, external_id)
        try:
            if customer is None:
                return _create(repo, organization_id, email, external_id, full_name, meta_data)
            return _update(repo, customer, email, external_id, full_name)
        except IntegrityError:
            repo.db.rollback()
            if attempt == ATTEMPTS - 1:
                raise


def _find(repo, organization_id, email, external_id) -> Optional[Customer]:
    if external_id:
        customer = repo.get_customer_by_external_id(external_id, organization_id)
        if customer is not None:
            return customer
    customer = _by_email(repo, organization_id, email) if email else None
    if customer is not None and customer.merged_into_customer_id:
        customer = repo.resolve_merged(customer.id)
    if customer is not None and external_id and customer.external_id:
        logger.info(f"Customer {customer.id} has another external id; signing in someone else")
        return None
    return customer


def _by_email(repo, organization_id, email) -> Optional[Customer]:
    """As written, else in lowercase: some callers store it that way."""
    customer = repo.get_customer_by_email(email, organization_id)
    if customer is None and email != email.lower():
        customer = repo.get_customer_by_email(email.lower(), organization_id)
    return customer


def _create(repo, organization_id, email, external_id, full_name, meta_data) -> Customer:
    if not email or (external_id and _by_email(repo, organization_id, email) is not None):
        email = repo.anonymous_email()
    customer = Customer(
        email=email,
        external_id=external_id,
        full_name=full_name,
        meta_data=meta_data,
        is_authenticated=True,
        organization_id=organization_id,
    )
    repo.db.add(customer)
    repo.db.commit()
    repo.db.refresh(customer)
    logger.info(f"Identified new customer {customer.id}")
    return customer


def _update(repo, customer, email, external_id, full_name) -> Customer:
    changes = {"is_authenticated": True}
    if full_name:
        changes["full_name"] = full_name
    if external_id:
        changes["external_id"] = external_id
        if _takes_email(repo, customer, email):
            changes["email"] = email
    changes = {name: value for name, value in changes.items() if getattr(customer, name) != value}
    if changes:
        for name, value in changes.items():
            setattr(customer, name, value)
        repo.db.commit()
    return customer


def _takes_email(repo, customer, email) -> bool:
    """Whether to store the email the app now gives for a person it named by id."""
    if not email or email.lower() == (customer.email or "").lower():
        return False
    if _by_email(repo, customer.organization_id, email) is not None:
        logger.info(f"Email given for customer {customer.id} belongs to someone else; not changing it")
        return False
    return True
