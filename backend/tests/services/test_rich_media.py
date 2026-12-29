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

The rich media extension point (app/services/rich_media.py): nothing changes
without an extension, a broken one costs only what it adds, and an added kind of
file is taken where the organization and the agent have it.
"""

import base64
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from bs4 import BeautifulSoup

from app.core.enterprise_hooks import EnterpriseHookBroken
from app.services import rich_media
from app.services.file_kinds import FileKind
from app.services.file_upload_service import ALLOWED_FILE_TYPES, FILE_TYPE_CATEGORIES, MAX_FILE_SIZE, FileUploadService
from app.services.help_center_content import render_article_html, to_plain_text
from app.services.visitor_attachments import added_file_kinds, attachment_types

RECORDING = "audio/x-test"
KIND = FileKind(category="recordings", label="Recording", types={".rec": RECORDING}, max_bytes=2 * MAX_FILE_SIZE,
                matches=lambda content, content_type: content.startswith(b"REC"))


@pytest.fixture
def install(monkeypatch):
    def install(extension):
        def hook(module, name):
            if isinstance(extension, Exception):
                raise extension
            return extension
        monkeypatch.setattr(rich_media, "enterprise_hook", hook)
    return install


@pytest.fixture
def has_recordings(install):
    """The organizations that may send a recording."""
    organizations = {"org"}
    install(SimpleNamespace(file_kinds=(KIND,), file_kinds_for=lambda db, org: (KIND,) if org in organizations else ()))
    return organizations


def _agent(*categories):
    return SimpleNamespace(allowed_attachment_types=list(categories) or None)


@pytest.mark.asyncio
@pytest.mark.parametrize("extension", [
    None,
    EnterpriseHookBroken("missing dependency"),
    # Installed, and failing at everything it is asked
    MagicMock(spec=[]),
])
async def test_without_a_working_extension_the_core_goes_on_alone(install, extension):
    install(extension)
    soup = BeautifulSoup('<p>Hi</p><iframe src="https://player.example/1"></iframe>', "html.parser")
    before = str(soup)
    rich_media.mark_imported_embeds(soup, "https://x.com")
    rich_media.keep_page_embeds(soup)
    assert str(soup) == before
    assert rich_media.article_embeds(None, "org") is None
    assert rich_media.page_media(soup, None) == []
    assert await rich_media.answer_files(None, [{"url": "https://x.com/a.png"}]) == []
    assert rich_media.known_file_kinds() == rich_media.file_kinds(None, "org") == ()
    assert to_plain_text("Hello **there**") == "Hello there"
    assert attachment_types(None, "org", _agent()) == ALLOWED_FILE_TYPES


def test_a_page_cannot_bring_markdown_in_our_own_tag(install):
    install(None)
    soup = BeautifulSoup('<p>Hi</p><cm-embed markdown="[x](javascript:alert(1))"></cm-embed>', "html.parser")
    rich_media.mark_imported_embeds(soup, "https://x.com")
    assert str(soup) == "<p>Hi</p>"


def test_an_article_without_embeds_is_only_markdown():
    html = render_article_html('![Clip](https://x.com/a.png)\n\n<iframe src="https://player.example/1"></iframe>')
    assert "<img" in html and "<iframe" not in html


def test_an_added_kind_of_file_is_checked_by_its_own_rules(has_recordings):
    FileUploadService.check_type("call.rec", RECORDING, {RECORDING})
    FileUploadService.check_content("call.rec", RECORDING, b"REC1")
    with pytest.raises(ValueError):
        FileUploadService.check_content("call.rec", RECORDING, b"<html>")
    for filename in ("call.html", "call", "call.rec.svg"):
        with pytest.raises(ValueError):
            FileUploadService.check_type(filename, RECORDING, {RECORDING})
    assert FileUploadService.validate_file_size(KIND.max_bytes, RECORDING) == (True, None)
    allowed, error = FileUploadService.validate_file_size(KIND.max_bytes + 1, RECORDING)
    assert not allowed and error.startswith("Recording size exceeds")
    assert FileUploadService.get_friendly_allowed_types_message({RECORDING}) == "REC"


@pytest.mark.asyncio
async def test_an_added_kind_is_never_taken_by_default(has_recordings):
    file = {"content": base64.b64encode(b"REC1").decode(), "filename": "call.rec", "content_type": RECORDING}
    with pytest.raises(ValueError, match="not allowed"):
        await FileUploadService.upload_file(file, org_id="org")


@pytest.mark.parametrize("organization, categories, expected", [
    ("org", (), ALLOWED_FILE_TYPES | {RECORDING}),
    ("org", ("images",), FILE_TYPE_CATEGORIES["images"]),
    ("org", ("Images", "Recordings"), FILE_TYPE_CATEGORIES["images"] | {RECORDING}),
    ("org", ("recordings",), {RECORDING}),
    ("other", (), ALLOWED_FILE_TYPES),
    ("other", ("images", "recordings"), FILE_TYPE_CATEGORIES["images"]),
    # Limited to a kind the organization lost: nothing, not everything
    ("other", ("recordings",), set()),
])
def test_a_chat_takes_what_the_organization_has_and_the_agent_allows(has_recordings, organization, categories, expected):
    assert attachment_types(None, organization, _agent(*categories)) == expected


def test_a_chat_without_an_agent_takes_what_its_organization_has(has_recordings):
    assert attachment_types(None, "org", None) == ALLOWED_FILE_TYPES | {RECORDING}


def test_composers_are_told_what_an_added_kind_takes(has_recordings):
    [kind] = added_file_kinds(None, "org", None)
    assert kind.for_clients() == {"category": "recordings", "types": {".rec": RECORDING}, "max_bytes": KIND.max_bytes}
