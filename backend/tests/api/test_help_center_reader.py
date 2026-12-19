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

The team's help center in the dashboard: any member reads the published
articles and asks the AI, published site or not.
"""

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.main  # noqa: F401 — ensures routers are registered on the FastAPI app
from app.core.application import app
from app.core.auth import get_current_user
from app.database import get_db
from app.models.faq import FAQ, FAQStatus
from app.models.help_center import HelpCenterSettings
from app.repositories.faq import FAQRepository
from app.services.help_center_ask import ASK_LIMIT_PER_MINUTE

BASE = "/api/v1/help-center/reader"


@pytest.fixture(autouse=True)
def _plan_has_it():
    with patch("app.services.help_center_access.feature_allowed", return_value=True), \
         patch("app.services.help_center_access.check_feature_access", return_value=None):
        yield


@pytest.fixture
def client(db, test_user):
    """Signed in as a member whose role has no knowledge permissions."""
    assert not any(p.name == "manage_knowledge" for p in test_user.role.permissions)

    async def override_user():
        return test_user

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_db] = override_db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def site(db, test_organization, test_agent):
    """Set up but not published: kept for the team."""
    row = HelpCenterSettings(organization_id=test_organization.id, slug="acme", enabled=False,
                             agent_id=test_agent.id, ai_search_enabled=True)
    db.add(row)
    db.commit()
    return row


def _faq(db, org_id, question, slug, status=FAQStatus.PUBLISHED, category="Account", answer="Use the link."):
    return FAQRepository(db).create(FAQ(organization_id=org_id, question=question, answer=answer,
                                        slug=slug, status=status, category=category))


def test_signed_out_gets_nothing(db, site):
    app.dependency_overrides[get_db] = lambda: db
    try:
        assert TestClient(app).get(BASE).status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_any_member_reads_the_published_articles_of_an_unpublished_site(client, db, site, test_organization):
    _faq(db, test_organization.id, "How do I reset my password?", "reset-password")
    _faq(db, test_organization.id, "Where are invoices?", "invoices", category="Billing")
    _faq(db, test_organization.id, "A draft", "draft", status=FAQStatus.DRAFT)
    _faq(db, uuid4(), "Another workspace's", "theirs")
    body = client.get(BASE).json()
    assert [(t["name"], [a["question"] for a in t["articles"]]) for t in body["topics"]] == [
        ("Account", ["How do I reset my password?"]), ("Billing", ["Where are invoices?"])]
    assert body["topics"][0]["articles"][0] == {
        "slug": "reset-password", "question": "How do I reset my password?", "excerpt": "Use the link."}
    assert body["topics"][0]["color"].startswith("#")
    assert body["can_ask"] is True


def test_a_topic_with_nothing_to_open_is_left_out(client, db, site, test_organization):
    _faq(db, test_organization.id, "No address yet", None, category="Drafted elsewhere")
    _faq(db, test_organization.id, "Where are invoices?", "invoices", category="Billing")
    assert [t["name"] for t in client.get(BASE).json()["topics"]] == ["Billing"]


def test_search(client, db, site, test_organization):
    _faq(db, test_organization.id, "How do I reset my password?", "reset-password")
    _faq(db, test_organization.id, "Where are invoices?", "invoices", category="Billing")
    topics = client.get(BASE, params={"q": "invoice"}).json()["topics"]
    assert [a["slug"] for t in topics for a in t["articles"]] == ["invoices"]
    assert client.get(BASE, params={"q": "x" * 201}).status_code == 422


def test_before_the_help_center_is_set_up(client):
    assert client.get(BASE).json() == {"topics": [], "can_ask": False}


def test_the_public_site_only_while_it_is_live(client, db, site):
    # Not published: kept for the team, nothing to open
    assert client.get(f"{BASE}/site").json() == {"url": None}
    site.enabled = True
    db.commit()
    assert client.get(f"{BASE}/site").json()["url"].endswith("/help/acme")


def test_a_plan_without_the_help_center(client, site):
    refused = HTTPException(status_code=403, detail="Upgrade")
    with patch("app.services.help_center_access.check_feature_access", side_effect=refused):
        assert client.get(BASE).status_code == 403
        assert client.get(f"{BASE}/articles/reset-password").status_code == 403
        assert client.post(f"{BASE}/ask", json={"question": "How do I reset?"}).status_code == 403


def test_an_article(client, db, site, test_organization):
    answer = "See [billing](/a/invoices) and ![shot](/api/v1/uploads/help_center/x.png)\n\n<script>alert(1)</script>"
    _faq(db, test_organization.id, "How do I reset my password?", "reset-password", answer=answer)
    _faq(db, test_organization.id, "Can I change my email?", "change-email")
    body = client.get(f"{BASE}/articles/reset-password").json()
    assert body["question"] == "How do I reset my password?" and body["category"] == "Account"
    # Links to other articles open in the dashboard; nothing unsafe survives
    assert 'href="/help-center/a/invoices"' in body["answer_html"]
    assert 'src="/api/v1/uploads/help_center/x.png"' in body["answer_html"]
    assert "<script" not in body["answer_html"]
    assert body["read_time"]
    assert body["related"] == [{"slug": "change-email", "question": "Can I change my email?"}]


def test_an_article_links_to_the_public_site_only_while_it_is_live(client, db, site, test_organization):
    _faq(db, test_organization.id, "How do I reset my password?", "reset-password")
    moved = _faq(db, test_organization.id, "Where are invoices?", "invoices")
    moved.url_path = "/docs/billing invoices"
    db.commit()
    # Kept for the team: no link a customer could not open
    assert client.get(f"{BASE}/articles/reset-password").json()["public_url"] is None
    site.enabled = True
    db.commit()
    assert client.get(f"{BASE}/articles/reset-password").json()["public_url"].endswith("/help/acme/a/reset-password")
    # An article that kept its old address is linked there
    assert client.get(f"{BASE}/articles/invoices").json()["public_url"].endswith("/help/acme/docs/billing%20invoices")


@pytest.mark.parametrize("slug,status,org", [
    ("missing", FAQStatus.PUBLISHED, None),
    ("a-draft", FAQStatus.DRAFT, None),
    ("theirs", FAQStatus.PUBLISHED, "other"),
])
def test_articles_the_team_cannot_read(client, db, site, test_organization, slug, status, org):
    if slug != "missing":
        _faq(db, uuid4() if org else test_organization.id, "Q", slug, status=status)
    assert client.get(f"{BASE}/articles/{slug}").status_code == 404


def test_ask(client, site):
    with patch("app.services.help_center_ask.answer_question", new=AsyncMock(return_value="Use the link.")) as answer:
        r = client.post(f"{BASE}/ask", json={"question": "How do I reset my password?"})
    assert r.status_code == 200 and r.json() == {"answer": "Use the link."}
    assert answer.await_args.args[2] == "How do I reset my password?"


def test_ask_is_limited_per_member(client, site, test_user):
    with patch("app.services.help_center_ask.allow_request", return_value=False) as allow, \
         patch("app.services.help_center_ask.answer_question", new=AsyncMock()) as answer:
        assert client.post(f"{BASE}/ask", json={"question": "How do I reset?"}).status_code == 429
    assert allow.call_args_list[0].args == (f"ask:user:{test_user.id}:1m", ASK_LIMIT_PER_MINUTE, 60)
    answer.assert_not_awaited()


def test_ask_needs_it_turned_on(client, db, site):
    site.ai_search_enabled = False
    db.commit()
    assert client.post(f"{BASE}/ask", json={"question": "How do I reset?"}).status_code == 404


def test_ask_before_the_help_center_is_set_up(client):
    assert client.post(f"{BASE}/ask", json={"question": "How do I reset?"}).status_code == 404


def test_ask_rejects_a_question_too_short(client, site):
    assert client.post(f"{BASE}/ask", json={"question": "Hi"}).status_code == 422
