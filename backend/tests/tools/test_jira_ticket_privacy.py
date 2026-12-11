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

The AI tells a visitor about a Jira issue only if it was raised in their own
chats: the connected Jira holds every customer's, and the team's own.
"""

import json
from contextlib import nullcontext
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.models.channels import ChannelAccount, ChannelConversation
from app.models.customer import Customer
from app.models.jira import JiraToken
from app.models.session_to_agent import SessionStatus, SessionToAgent
from app.tools.jira_toolkit import JiraTools

BROWSER = "browser-a"


@pytest.fixture
def jira():
    """Jira, which answers for any issue it is asked about."""
    answer = MagicMock(status_code=200)
    answer.json.return_value = {"fields": {"summary": "Login fails", "status": {"name": "To Do"}}}
    with patch("requests.get", return_value=answer) as get, \
         patch("app.tools.jira_toolkit.JiraService") as service:
        service.return_value.validate_token.return_value = True
        yield get


@pytest.fixture
def chat(db, test_organization_id, test_agent, jira):
    db.add(JiraToken(organization_id=test_organization_id, access_token="a", refresh_token="r", token_type="Bearer",
                     expires_at=datetime.utcnow() + timedelta(days=1), cloud_id="cloud",
                     site_url="https://acme.atlassian.net"))
    db.commit()

    def make(customer, issue=None, key=BROWSER, integration="JIRA", channel="web"):
        session = SessionToAgent(session_id=uuid4(), customer_id=customer.id, agent_id=test_agent.id,
                                 organization_id=test_organization_id, status=SessionStatus.OPEN, channel=channel,
                                 conversation_key=key, ticket_id=issue, integration_type=integration if issue else None)
        db.add(session)
        db.commit()
        return session

    with patch("app.tools.jira_toolkit.SessionLocal", return_value=nullcontext(db)):
        yield make


@pytest.fixture
def telegram_chat(db, chat):
    def make(customer, conversation_id, issue=None):
        account = db.query(ChannelAccount).first()
        if account is None:
            account = ChannelAccount(organization_id=customer.organization_id, channel_type="telegram",
                                     external_account_id="bot", encrypted_credentials="x", webhook_secret="x")
            db.add(account)
            db.commit()
        session = chat(customer, issue=issue, key=None, channel="telegram")
        db.add(ChannelConversation(channel_account_id=account.id, channel_type="telegram",
                                   session_id=session.session_id, organization_id=session.organization_id,
                                   agent_id=session.agent_id, customer_id=customer.id,
                                   external_conversation_id=conversation_id, external_user_id="u1"))
        db.commit()
        return session

    return make


@pytest.fixture
def customer(db, test_organization_id):
    def make(key=BROWSER):
        customer = Customer(email=f"{uuid4().hex}@noemail.com", organization_id=test_organization_id,
                            conversation_key=key)
        db.add(customer)
        db.commit()
        return customer

    return make


def ask(chat, issue=None) -> dict:
    tools = JiraTools(str(chat.agent_id), str(chat.organization_id), str(chat.session_id))
    return json.loads(tools.get_ticket_status(issue))


@pytest.mark.parametrize("issue", [None, "SUP-1", "sup-1", " SUP-1 "])
def test_the_chats_own_issue(chat, customer, issue):
    found = ask(chat(customer(), issue="SUP-1"), issue)
    assert (found["success"], found["ticket_id"], found["ticket_status"]) == (True, "SUP-1", "To Do")


def test_the_chats_own_issue_is_found_before_another_is_created(chat, customer):
    mine = chat(customer(), issue="SUP-1")
    tools = JiraTools(str(mine.agent_id), str(mine.organization_id), str(mine.session_id))
    assert json.loads(tools.check_existing_ticket())["ticket_status"] == "To Do"


def test_one_of_theirs_from_an_earlier_chat(chat, customer):
    visitor = customer()
    chat(visitor, issue="SUP-1")
    assert ask(chat(visitor), "SUP-1")["ticket_status"] == "To Do"


def test_one_of_theirs_from_an_earlier_private_chat_on_a_channel(telegram_chat, customer):
    person = customer(key=None)
    telegram_chat(person, "4242", issue="SUP-1")
    assert ask(telegram_chat(person, "4242"), "SUP-1")["success"] is True


class TestNotTold:
    """Same answer as for an issue that doesn't exist, and Jira isn't even asked."""

    def _not_told(self, jira, chat, issue):
        assert ask(chat, issue) == ask(chat, "NOPE-1")
        jira.assert_not_called()

    def test_another_customers_issue(self, chat, customer, jira):
        chat(customer(key="browser-b"), issue="SUP-1", key="browser-b")
        self._not_told(jira, chat(customer()), "SUP-1")

    def test_an_issue_the_team_opened_themselves(self, chat, customer, jira):
        self._not_told(jira, chat(customer(), issue="SUP-1"), "HR-7")

    def test_the_customer_is_only_who_the_visitor_says_they_are(self, chat, customer, jira):
        owner = customer()
        chat(owner, issue="SUP-1")
        self._not_told(jira, chat(owner, key="browser-b"), "SUP-1")

    def test_an_issue_raised_by_someone_posing_as_the_customer(self, chat, customer, jira):
        signed_in = customer(key=None)
        chat(signed_in, issue="SUP-1", key="browser-b")
        self._not_told(jira, chat(signed_in, key=None), "SUP-1")

    def test_a_ticket_that_is_not_jiras(self, chat, customer, jira):
        visitor = customer()
        chat(visitor, issue="TKT-1", integration="NATIVE")
        self._not_told(jira, chat(visitor), "TKT-1")

    # Anyone in a group may be the one asking, or the one who raised it
    @pytest.mark.parametrize("raised_in,asked_in", [("4242", "-100200"), ("-100200", "4242")])
    def test_between_a_group_and_a_private_chat(self, telegram_chat, customer, jira, raised_in, asked_in):
        person = customer(key=None)
        telegram_chat(person, raised_in, issue="SUP-1")
        self._not_told(jira, telegram_chat(person, asked_in), "SUP-1")

    @pytest.mark.parametrize("issue", ["SUP-1/comment", "../search?jql=project=HR", "SUP-1?expand=names"])
    def test_anything_but_an_issue_key(self, chat, customer, jira, issue):
        self._not_told(jira, chat(customer(), issue="SUP-1"), issue)

    def test_a_chat_without_one(self, chat, customer, jira):
        assert ask(chat(customer()))["success"] is False
        jira.assert_not_called()
