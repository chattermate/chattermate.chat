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

The access-gate extension point (services/help_center_gate.py): every help
center is public without one; a registered gate is asked before every page,
Ask AI and feedback request, serves /access/*, and makes the staff link; and a
gate that fails, or one installed but never registered, keeps the site shut.
"""

from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.testclient import TestClient

import app.main  # noqa: F401 — registers the admin routers on the main app
from app.api.help_center_public import public_app
from app.core.application import app as main_app
from app.core.auth import get_current_user
from app.core.config import settings
from app.core.help_center_host import HelpCenterHostMiddleware
from app.database import get_db
from app.models.faq import FAQ, FAQStatus
from app.models.help_center import HelpCenterSettings, SSLStatus
from app.repositories.faq import FAQRepository
from app.services import help_center_gate
from app.services.help_center_gate import Decision

HOST = "test-org.chattermate.help"
LOGIN = "https://app.example.com/login"
BASE = "/api/v1/help-center"


class FakeGate:
    """Private unless the request carries `?let=me-in`."""

    def __init__(self, private=True, listed=True):
        self.private = private
        self.listed = listed
        self.handled = []

    def check(self, request, db, row):
        if not self.private:
            return Decision()
        if request.query_params.get("let") == "me-in":
            return Decision(private=True)
        return Decision(private=True, response=RedirectResponse(LOGIN, status_code=302))

    def is_private(self, db, row):
        return self.private

    async def handle(self, request, db, row, path):
        self.handled.append((request.method, path))
        return PlainTextResponse(f"gate:{path}")

    def listed_for_visitors(self, db, row):
        return self.listed

    def staff_link(self, db, row, user, site_url, return_to=None):
        return f"{site_url}/access/staff?for={user.email}" + (f"&to={return_to}" if return_to else "")


class BrokenGate(FakeGate):
    def check(self, request, db, row):
        raise RuntimeError("boom")

    def is_private(self, db, row):
        raise RuntimeError("boom")

    async def handle(self, request, db, row, path):
        raise RuntimeError("boom")

    def listed_for_visitors(self, db, row):
        raise RuntimeError("boom")

    def staff_link(self, db, row, user, site_url, return_to=None):
        raise RuntimeError("boom")


class OlderGate:
    """A gate from before team-only sites and return_to (an extension deployed
    behind this code): no listed_for_visitors, and staff_link without return_to."""

    def check(self, request, db, row):
        return Decision(private=True)

    def is_private(self, db, row):
        return True

    async def handle(self, request, db, row, path):
        return None

    def staff_link(self, db, row, user, site_url):
        return f"{site_url}/access/staff?for={user.email}"


@pytest.fixture(autouse=True)
def _plans_open_and_no_gate():
    help_center_gate.reset()
    with patch("app.services.help_center_public.help_center_allowed", return_value=True), \
         patch("app.services.help_center_access.feature_allowed", return_value=True), \
         patch("app.services.help_center_access.check_feature_access", return_value=None):
        yield
    help_center_gate.reset()


@pytest.fixture
def client(db):
    def override_db():
        yield db

    public_app.dependency_overrides[get_db] = override_db
    yield TestClient(public_app, follow_redirects=False)
    public_app.dependency_overrides.clear()


async def _not_found_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 404, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"main app"})


@pytest.fixture
def site(db, test_organization):
    row = HelpCenterSettings(organization_id=test_organization.id, slug="test-org", enabled=True,
                             brand_color="#4338CA")
    db.add(row)
    db.commit()
    FAQRepository(db).create(FAQ(
        organization_id=test_organization.id, question="How do I reset my password?", answer="Use the link.",
        category="Account", status=FAQStatus.PUBLISHED, slug="reset-password",
    ))
    return row


def _get(client, path):
    return client.get(path, headers={"host": HOST})


# ---------- no gate: public, as always ----------

def test_without_a_gate_every_help_center_is_public(client, site):
    page = _get(client, "/a/reset-password")
    assert page.status_code == 200
    assert page.headers["cache-control"] == "public, max-age=60"
    assert "x-robots-tag" not in page.headers
    assert "reset-password" in _get(client, "/sitemap.xml").text
    assert "Allow: /" in _get(client, "/robots.txt").text


@pytest.mark.parametrize("method", ["get", "post"])
def test_without_a_gate_access_routes_are_not_found(client, site, method):
    assert getattr(client, method)("/access/jwt", headers={"host": HOST}).status_code == 404


def test_an_installed_gate_that_never_registered_serves_nothing(client, site):
    with patch.object(help_center_gate, "_extension_installed", return_value=True):
        page = _get(client, "/a/reset-password")
        assert page.status_code == 503
        assert "Use the link" not in page.text
        assert _get(client, "/sitemap.xml").status_code == 404
        assert "Disallow: /" in _get(client, "/robots.txt").text


# ---------- offered to visitors (the chat widget) ----------

def test_without_a_gate_every_site_is_listed(db, site):
    assert help_center_gate.listed_for_visitors(db, site) is True


@pytest.mark.parametrize("listed", [True, False])
def test_the_gate_says_whether_a_site_is_listed(db, site, listed):
    help_center_gate.register(FakeGate(listed=listed))
    assert help_center_gate.listed_for_visitors(db, site) is listed


def test_a_failing_gate_hides_the_site_from_visitors(db, site):
    help_center_gate.register(BrokenGate())
    assert help_center_gate.listed_for_visitors(db, site) is False


def test_an_installed_gate_that_never_registered_hides_the_site(db, site):
    with patch.object(help_center_gate, "_extension_installed", return_value=True):
        assert help_center_gate.listed_for_visitors(db, site) is False


# ---------- a private site ----------

@pytest.mark.parametrize("path", ["/", "/a/reset-password", "/kb/old-article"])
def test_the_gate_answers_every_page(client, site, path):
    help_center_gate.register(FakeGate())
    r = _get(client, path)
    assert r.status_code == 302
    assert r.headers["location"] == LOGIN
    assert r.headers["cache-control"] == "private, no-store"
    assert r.headers["x-robots-tag"] == "noindex, nofollow"


def test_ask_and_feedback_go_through_the_gate(client, site):
    help_center_gate.register(FakeGate())
    assert client.post("/ask", json={"question": "reset password?"}, headers={"host": HOST}).status_code == 302
    assert client.post("/a/reset-password/feedback", json={"helpful": True},
                       headers={"host": HOST}).status_code == 302


def test_a_visitor_the_gate_lets_in_gets_a_private_page(client, site):
    help_center_gate.register(FakeGate())
    page = _get(client, "/a/reset-password?let=me-in")
    assert page.status_code == 200
    assert "Use the link" in page.text
    assert page.headers["cache-control"] == "private, no-store"
    assert page.headers["x-robots-tag"] == "noindex, nofollow"


def test_crawlers_get_nothing_from_a_private_site(client, site):
    help_center_gate.register(FakeGate())
    sitemap = _get(client, "/sitemap.xml")
    assert sitemap.status_code == 404
    assert sitemap.headers["cache-control"] == "private, no-store"
    robots = _get(client, "/robots.txt")
    assert robots.text == "User-agent: *\nDisallow: /\n"


def test_a_public_site_under_a_gate_is_unchanged(client, site):
    help_center_gate.register(FakeGate(private=False))
    page = _get(client, "/a/reset-password")
    assert page.status_code == 200
    assert page.headers["cache-control"] == "public, max-age=60"
    assert "Allow: /" in _get(client, "/robots.txt").text


@pytest.mark.parametrize("method", ["get", "post"])
def test_access_routes_go_to_the_gate(client, site, method):
    gate = FakeGate()
    help_center_gate.register(gate)
    r = getattr(client, method)("/access/jwt", headers={"host": HOST})
    assert r.status_code == 200
    assert r.text == "gate:jwt"
    assert r.headers["cache-control"] == "private, no-store"
    assert gate.handled == [(method.upper(), "jwt")]


def test_access_routes_need_a_help_center(client, site):
    help_center_gate.register(FakeGate())
    assert client.get("/access/jwt", headers={"host": "nobody.chattermate.help"}).status_code == 404


def test_a_failing_gate_keeps_the_site_shut(client, site):
    help_center_gate.register(BrokenGate())
    page = _get(client, "/a/reset-password")
    assert page.status_code == 503
    assert "Use the link" not in page.text
    assert page.headers["cache-control"] == "private, no-store"
    assert _get(client, "/sitemap.xml").status_code == 404
    access = _get(client, "/access/jwt")
    assert access.status_code == 503
    assert access.headers["cache-control"] == "private, no-store"


def test_path_mode_goes_through_the_gate(db, site, monkeypatch):
    monkeypatch.setattr(settings, "HELP_CENTER_PUBLIC_MODE", "path")
    help_center_gate.register(FakeGate())

    def override_db():
        yield db

    public_app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(HelpCenterHostMiddleware(_not_found_app, public_app), follow_redirects=False)
        r = client.get("/help/test-org/a/reset-password", headers={"host": "localhost"})
        assert r.status_code == 302
        assert client.get("/help/test-org/access/jwt", headers={"host": "localhost"}).text == "gate:jwt"
    finally:
        public_app.dependency_overrides.clear()


# ---------- dashboard ----------

def _signed_in_as(db, user):
    async def override_user():
        return user

    def override_db():
        yield db

    main_app.dependency_overrides[get_current_user] = override_user
    main_app.dependency_overrides[get_db] = override_db
    return TestClient(main_app)


@pytest.fixture
def admin(db, test_user):
    from app.models.permission import Permission
    perm = Permission(name="manage_knowledge")
    db.add(perm)
    test_user.role.permissions.append(perm)
    db.commit()
    yield _signed_in_as(db, test_user)
    main_app.dependency_overrides.clear()


@pytest.fixture
def agent(db, test_user):
    """A member with no knowledge permissions at all (the default Agent role)."""
    yield _signed_in_as(db, test_user)
    main_app.dependency_overrides.clear()


def test_settings_say_whether_the_site_is_private(admin, site):
    assert admin.get(f"{BASE}/settings").json()["private"] is False
    help_center_gate.register(FakeGate())
    assert admin.get(f"{BASE}/settings").json()["private"] is True


def test_open_link_is_the_site_when_public(admin, site, monkeypatch):
    monkeypatch.setattr(settings, "HELP_CENTER_PUBLIC_MODE", "subdomain")
    monkeypatch.setattr(settings, "HELP_CENTER_BASE_DOMAIN", "chattermate.help")
    url = admin.post(f"{BASE}/open-link").json()["url"]
    assert url.endswith("test-org.chattermate.help/")


@pytest.mark.parametrize("mode,expected", [
    ("subdomain", "https://test-org.chattermate.help/a/reset-password"),
    # in path mode the page path already carries the site's prefix
    ("path", "https://api.example.com/help/test-org/a/reset-password"),
])
def test_open_link_lands_on_the_page_of_a_public_site(admin, site, monkeypatch, mode, expected):
    monkeypatch.setattr(settings, "HELP_CENTER_PUBLIC_MODE", mode)
    monkeypatch.setattr(settings, "HELP_CENTER_BASE_DOMAIN", "chattermate.help")
    monkeypatch.setattr(settings, "BACKEND_URL", "https://api.example.com")
    return_to = "/a/reset-password" if mode == "subdomain" else "/help/test-org/a/reset-password"
    assert admin.post(f"{BASE}/open-link", json={"return_to": return_to}).json()["url"] == expected


def test_open_link_stays_on_the_site_in_path_mode(admin, site, monkeypatch):
    # A path on the API's origin that isn't the help center's lands on its home page
    monkeypatch.setattr(settings, "HELP_CENTER_PUBLIC_MODE", "path")
    monkeypatch.setattr(settings, "BACKEND_URL", "https://api.example.com")
    url = admin.post(f"{BASE}/open-link", json={"return_to": "/api/v1/users/me"}).json()["url"]
    assert url == "https://api.example.com/help/test-org/"


def test_open_link_skips_a_custom_domain_until_its_certificate_is_issued(admin, db, site, monkeypatch):
    monkeypatch.setattr(settings, "HELP_CENTER_PUBLIC_MODE", "subdomain")
    monkeypatch.setattr(settings, "HELP_CENTER_BASE_DOMAIN", "chattermate.help")
    site.custom_domain, site.ssl_status = "docs.acme.com", SSLStatus.PENDING
    site.txt_record_verified = site.cname_record_verified = True
    db.commit()
    assert admin.post(f"{BASE}/open-link").json()["url"] == "https://test-org.chattermate.help/"
    site.ssl_status = SSLStatus.ACTIVE
    db.commit()
    assert admin.post(f"{BASE}/open-link").json()["url"] == "https://docs.acme.com/"


def test_a_gate_from_before_team_sites_still_works(admin, db, site, test_user, monkeypatch):
    monkeypatch.setattr(settings, "HELP_CENTER_PUBLIC_MODE", "subdomain")
    monkeypatch.setattr(settings, "HELP_CENTER_BASE_DOMAIN", "chattermate.help")
    help_center_gate.register(OlderGate())
    # every site it guards is still offered to visitors
    assert help_center_gate.listed_for_visitors(db, site) is True
    url = admin.post(f"{BASE}/open-link").json()["url"]
    assert url == f"https://test-org.chattermate.help/access/staff?for={test_user.email}"


def test_open_link_comes_from_the_gate_when_private(admin, site, test_user, monkeypatch):
    monkeypatch.setattr(settings, "HELP_CENTER_PUBLIC_MODE", "subdomain")
    monkeypatch.setattr(settings, "HELP_CENTER_BASE_DOMAIN", "chattermate.help")
    help_center_gate.register(FakeGate())
    url = admin.post(f"{BASE}/open-link").json()["url"]
    assert url.endswith(f"test-org.chattermate.help/access/staff?for={test_user.email}")


def test_open_link_needs_a_published_site(admin, db, site):
    site.enabled = False
    db.commit()
    assert admin.post(f"{BASE}/open-link").status_code == 400


def test_open_link_is_unavailable_when_the_gate_fails(admin, site):
    help_center_gate.register(BrokenGate())
    assert admin.post(f"{BASE}/open-link").status_code == 503


def test_any_member_may_open_a_private_site(agent, site, test_user, monkeypatch):
    monkeypatch.setattr(settings, "HELP_CENTER_PUBLIC_MODE", "subdomain")
    monkeypatch.setattr(settings, "HELP_CENTER_BASE_DOMAIN", "chattermate.help")
    help_center_gate.register(FakeGate())
    r = agent.post(f"{BASE}/open-link", json={"help_center_id": str(site.id), "return_to": "/a/reset-password"})
    assert r.status_code == 200
    assert r.json()["url"].endswith(f"/access/staff?for={test_user.email}&to=/a/reset-password")


@pytest.mark.parametrize("return_to", ["https://evil.example/", "//evil.example/x", "a/b", "/\\evil.example", ""])
def test_open_link_drops_anything_but_a_path_on_the_site(admin, site, return_to):
    help_center_gate.register(FakeGate())
    url = admin.post(f"{BASE}/open-link", json={"return_to": return_to}).json()["url"]
    assert "&to=" not in url


def test_open_link_refuses_a_path_too_long(admin, site):
    assert admin.post(f"{BASE}/open-link", json={"return_to": "/" + "a" * 2048}).status_code == 422


def test_open_link_for_another_workspaces_help_center(admin, site):
    r = admin.post(f"{BASE}/open-link", json={"help_center_id": str(uuid4())})
    assert r.status_code == 403
    assert "another workspace" in r.json()["detail"]


def test_open_link_for_another_workspace_when_ours_has_none(admin, db, test_organization):
    r = admin.post(f"{BASE}/open-link", json={"help_center_id": str(uuid4())})
    assert r.status_code == 403


def test_open_link_without_a_help_center(admin):
    assert admin.post(f"{BASE}/open-link").status_code == 400
