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

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.agents import transfer_agent
from app.agents.chat_agent import _EMPTY_TURN_FALLBACK
from app.api.session_to_agent import BACK_TO_AI_NOTICE
from app.api.widget_chat import CONVERSATION_GONE_MESSAGE
from app.models.agent import DEFAULT_OFFLINE_MESSAGE
from app.models.schemas.agent_customization import CustomizationCreate
from app.services import widget_language
from app.services.widget_language_choice import validate_choice
from app.services.agent_close import CLOSING_MESSAGE, RATING_QUESTION
from app.services.ai_access import AI_OFF_AWAY_NOTICE, AI_OFF_NOTICE, FORM_RECEIVED_NOTICE
from app.services.contact_capture import HANDOFF_FORM_TEXT, OFFLINE_FORM_TEXT
from app.services.host_action_runtime import UNFINISHED_REPLY
from app.services.human_routing import HUMAN_ONLY_ACK, QUEUED_FOR_HUMAN_NOTICE
from app.services.reply_limits import DAILY_LIMIT_MESSAGE, TOO_FAST_MESSAGE
from app.services.visitor_history import DEFAULT_TITLE
from app.services.workflow_execution import HANDOVER_FALLBACK_MESSAGE
from app.utils.guardrail_runtime import BLOCK_REPLY, LEAK_REPLY
from app.utils.response_parser import GENERIC_ERROR_MESSAGE

SERVER_TEXT_TS = Path(__file__).resolve().parents[3] / 'frontend' / 'src' / 'webclient' / 'server-text.ts'


def _agent(metadata=None, organization_id='org-1'):
    return SimpleNamespace(id='a-1', organization_id=organization_id,
                           customization=SimpleNamespace(customization_metadata=metadata))


class TestChoice:
    @pytest.mark.parametrize('value', ['auto', 'fr', 'pt-BR', 'zh-CN', 'fil'])
    def test_takes_auto_and_language_codes(self, value):
        assert validate_choice(value) == value

    @pytest.mark.parametrize('value', [None, ''])
    def test_empty_clears(self, value):
        assert validate_choice(value) is None

    @pytest.mark.parametrize('value', ['French', 'FR', 'fr_FR', 'x' * 20, 3, ['fr'], 'fr-<script>'])
    def test_refuses_anything_else(self, value):
        with pytest.raises(ValueError):
            validate_choice(value)

    def test_english_or_unset_or_junk_is_no_choice(self):
        assert widget_language.chosen_language(None) is None
        assert widget_language.chosen_language({}) is None
        assert widget_language.chosen_language({'language': 'en'}) is None
        assert widget_language.chosen_language({'language': 'nonsense!'}) is None
        assert widget_language.chosen_language({'language': 'fr'}) == 'fr'


class TestCustomizationWrite:
    def test_stores_a_valid_choice(self):
        written = CustomizationCreate(customization_metadata={'language': 'ar', 'avatar_style': 'x'})
        assert written.customization_metadata == {'language': 'ar', 'avatar_style': 'x'}

    def test_empty_choice_is_not_stored(self):
        written = CustomizationCreate(customization_metadata={'language': '', 'avatar_style': 'x'})
        assert written.customization_metadata == {'avatar_style': 'x'}

    def test_refuses_a_bad_choice(self):
        with pytest.raises(ValidationError):
            CustomizationCreate(customization_metadata={'language': 'Klingon'})


class TestVisitorPack:
    def test_asks_the_provider_with_the_visitor_browser_language(self, db):
        calls = []

        def provider(db, organization_id, choice, accept_language):
            calls.append((organization_id, choice, accept_language))
            return {'code': 'de', 'locale': 'de', 'dir': 'ltr', 'copy': {'loader': {'openChat': 'Chat öffnen'}}}

        pack = widget_language.visitor_pack(db, _agent({'language': 'auto'}), 'de-DE,de;q=0.9', provider)
        assert calls == [('org-1', 'auto', 'de-DE,de;q=0.9')]
        assert widget_language.loader_words(pack) == {'openChat': 'Chat öffnen'}

    def test_english_without_a_choice_or_a_provider(self, monkeypatch):
        never = pytest.fail
        assert widget_language.visitor_pack(None, _agent({}), None, never) is None
        assert widget_language.visitor_pack(None, _agent({'language': 'en'}), None, never) is None
        assert widget_language.visitor_pack(None, SimpleNamespace(customization=None), None, never) is None
        monkeypatch.setattr(widget_language, '_installed_pack', None)
        assert widget_language.visitor_pack(None, _agent({'language': 'fr'})) is None

    def test_a_failing_provider_leaves_the_widget_english(self, db):
        def provider(*_):
            raise RuntimeError('boom')
        assert widget_language.visitor_pack(db, _agent({'language': 'fr'}), None, provider) is None

    def test_a_failed_query_leaves_the_session_usable(self, db):
        # The start-up data goes on querying after the pack (prefetched widget data)
        def provider(session, *_):
            session.execute(text('SELECT * FROM no_such_table'))
        assert widget_language.visitor_pack(db, _agent({'language': 'fr'}), None, provider) is None
        assert db.execute(text('SELECT 1')).scalar() == 1

    def test_loader_words_of_nothing(self):
        assert widget_language.loader_words(None) is None
        assert widget_language.loader_words({'copy': {'loader': 'x'}}) is None


def _widget_server_texts() -> dict:
    """ENGLISH_SERVER_TEXT from the widget's server-text.ts, key -> text."""
    source = SERVER_TEXT_TS.read_text(encoding='utf-8')
    body = source.split('export const ENGLISH_SERVER_TEXT = {', 1)[1].split('\n}', 1)[0]
    # One quoted text per line, written without escapes (double quotes when it holds an apostrophe)
    return {key: text for key, _, text in re.findall(r"^\s+(\w+): (['\"])(.*)\2,$", body, re.M)}


def test_the_widget_knows_every_fixed_server_text_word_for_word():
    """The widget translates the server's texts by their English words
    (webclient/server-text.ts): a text changed here must change there too."""
    texts = set(_widget_server_texts().values())
    expected = {
        DEFAULT_OFFLINE_MESSAGE, QUEUED_FOR_HUMAN_NOTICE, HUMAN_ONLY_ACK, AI_OFF_NOTICE, AI_OFF_AWAY_NOTICE,
        FORM_RECEIVED_NOTICE, BACK_TO_AI_NOTICE, CLOSING_MESSAGE, f"{CLOSING_MESSAGE} {RATING_QUESTION}",
        DAILY_LIMIT_MESSAGE, TOO_FAST_MESSAGE, transfer_agent.TRANSFER_TIMEOUT_MESSAGE,
        transfer_agent.FOLLOW_UP_TIMEOUT_MESSAGE, transfer_agent.BUSY_TEAM_TIMEOUT_MESSAGE,
        HANDOVER_FALLBACK_MESSAGE, BLOCK_REPLY, LEAK_REPLY, _EMPTY_TURN_FALLBACK, GENERIC_ERROR_MESSAGE,
        UNFINISHED_REPLY, *HANDOFF_FORM_TEXT, *OFFLINE_FORM_TEXT, DEFAULT_TITLE, CONVERSATION_GONE_MESSAGE,
    }
    missing = expected - texts
    assert not missing, f"server-text.ts lacks: {missing}"
