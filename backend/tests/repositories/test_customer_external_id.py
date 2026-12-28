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

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.customer import Customer
from app.models.organization import Organization
from app.repositories.customer import CustomerRepository


@pytest.fixture
def repo(db):
    return CustomerRepository(db)


@pytest.fixture
def identify(repo, test_organization):
    def call(**named):
        return repo.identify(organization_id=named.pop("organization_id", test_organization.id), **named)
    return call


def _shown_email(customer):
    return CustomerRepository.display_email(customer.email)


def test_someone_without_an_email_is_created_and_found_again(identify):
    first = identify(external_id="42", full_name="Mei Chen")
    again = identify(external_id="42")

    assert again.id == first.id
    assert again.external_id == "42"
    assert again.is_authenticated is True
    assert again.full_name == "Mei Chen"
    assert _shown_email(again) is None


def test_two_people_without_an_email_stay_apart(identify):
    assert identify(external_id="42").id != identify(external_id="43").id


def test_ids_are_compared_exactly(identify):
    assert identify(external_id="ab").id != identify(external_id="AB").id


def test_the_same_id_in_two_organizations_is_two_people(db, identify):
    other = Organization(name="Other Org", domain="other.example")
    db.add(other)
    db.commit()

    assert identify(external_id="42").id != identify(external_id="42", organization_id=other.id).id


def test_a_customer_known_by_email_gets_the_id(identify):
    by_email = identify(email="mei@example.com", full_name="Mei Chen")
    with_id = identify(email="mei@example.com", external_id="42")

    assert with_id.id == by_email.id
    assert identify(external_id="42").id == by_email.id


def test_capitals_in_the_email_do_not_make_another_person(identify):
    by_email = identify(email="mei@example.com")
    with_id = identify(email="Mei@Example.com", external_id="42")

    assert with_id.id == by_email.id
    assert with_id.email == "mei@example.com"
    assert _shown_email(identify(email="Mei@Example.com", external_id="43")) is None


def test_the_id_wins_when_the_email_changes(identify):
    before = identify(email="old@example.com", external_id="42")
    after = identify(email="new@example.com", external_id="42")

    assert after.id == before.id
    assert after.email == "new@example.com"


def test_an_email_is_added_once_they_have_one(identify):
    before = identify(external_id="42")
    after = identify(email="mei@example.com", external_id="42")

    assert after.id == before.id
    assert after.email == "mei@example.com"


def test_leaving_the_email_out_keeps_it(identify):
    identify(email="mei@example.com", external_id="42")

    assert identify(external_id="42").email == "mei@example.com"


def test_an_email_of_someone_with_another_id_is_two_people(identify):
    first = identify(email="shared@example.com", external_id="42")
    second = identify(email="shared@example.com", external_id="43")

    assert second.id != first.id
    assert _shown_email(second) is None
    assert first.email == "shared@example.com"
    # And stays that way
    assert identify(email="shared@example.com", external_id="43").id == second.id


def test_changing_to_an_email_someone_else_has_keeps_the_old_one(identify):
    owner = identify(email="taken@example.com")
    customer = identify(email="mine@example.com", external_id="42")

    after = identify(email="taken@example.com", external_id="42")

    assert after.id == customer.id != owner.id
    assert after.email == "mine@example.com"


def test_by_email_alone_still_finds_someone_with_an_id(identify):
    customer = identify(email="mei@example.com", external_id="42")
    again = identify(email="mei@example.com")

    assert again.id == customer.id
    assert again.external_id == "42"


def test_the_id_goes_to_the_person_a_merged_customer_became(db, repo, identify, test_organization):
    survivor = identify(email="mei@work.example")
    merged = repo.create_customer("mei@home.example", test_organization.id)
    merged.merged_into_customer_id = survivor.id
    db.commit()

    customer = identify(external_id="42", email="mei@home.example")

    assert customer.id == survivor.id
    assert (customer.external_id, customer.email) == ("42", "mei@work.example")
    assert merged.external_id is None


def test_two_requests_at_once_make_one_person(repo, identify):
    winner = identify(external_id="42")
    lookup, calls = repo.get_customer_by_external_id, []

    def blind_the_first_time(*args):
        calls.append(args)
        return None if len(calls) == 1 else lookup(*args)

    repo.get_customer_by_external_id = blind_the_first_time

    assert identify(external_id="42", full_name="Mei Chen").id == winner.id
    assert len(calls) == 2


def test_the_database_refuses_a_second_person_with_the_id(db, identify, test_organization):
    identify(external_id="42")
    db.add(Customer(email="x@example.com", external_id="42", organization_id=test_organization.id))

    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_needs_an_id_or_an_email(identify):
    with pytest.raises(ValueError):
        identify()
