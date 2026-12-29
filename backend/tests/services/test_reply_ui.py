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


The reply seam: turn events, the installed chat UI layer, the email proof it
provides, and the visitor's languages.
"""

import sys
import types
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import text

from app.services import email_proof, reply_ui
from app.services.reply_ui import (
    EMAIL_CHECK_EVENT, TICKET_EVENT, TurnEvents,
)
from app.services.visitor_language import MAX_PREFERENCES, preferred_languages
from app.services.widget_reply import reply_payload


@pytest.fixture(autouse=True)
def no_installed_layer():
    reply_ui.install(None)
    email_proof.install(None)
    yield
    reply_ui.install(None)
    email_proof.install(None)


def _order():
    return {
        "id": "55", "name": "#1042", "created_at": "2026-11-03T10:00:00Z",
        "financial_status": "PAID", "fulfillment_status": "UNFULFILLED", "cancelled_at": None,
        "total_price": "45.00", "currency": "GBP", "shipping_address": None,
        "line_items": [{"name": "Mug", "quantity": 2, "price": "20.00", "currency": "GBP"}],
        "fulfillments": [],
    }


class TestTurnEvents:
    def test_keeps_events_in_order_and_resets(self):
        events = TurnEvents(["de"])
        events.add(TICKET_EVENT, {"number": "TKT-1", "status": "open"})
        events.add(EMAIL_CHECK_EVENT)
        assert [kind for kind, _ in events.all()] == [TICKET_EVENT, EMAIL_CHECK_EVENT]
        assert events.of(EMAIL_CHECK_EVENT) == [{}]
        events.reset()
        assert events.all() == [] and events.languages == ["de"]

    def test_an_events_data_is_its_own_copy(self):
        data = {"number": "TKT-1", "status": "open"}
        events = TurnEvents()
        events.add(TICKET_EVENT, data)
        data["status"] = "closed"
        assert events.of(TICKET_EVENT) == [{"number": "TKT-1", "status": "open"}]


def _layer(extras=None, keys=("blocks",)):
    layer = MagicMock()
    layer.payload_keys = frozenset(keys)
    layer.reply_extras.return_value = extras or {}
    return layer


class TestInstalledLayer:
    def test_an_installed_layer_draws_the_reply(self):
        layer = _layer({"blocks": [{"type": "x"}]})
        reply_ui.install(layer)
        events = TurnEvents()
        assert reply_ui.reply_extras(events) == {"blocks": [{"type": "x"}]}
        layer.reply_extras.assert_called_once_with(events)

    def test_only_the_layers_own_keys_are_taken(self):
        reply_ui.install(_layer({"blocks": [1], "cards": [2], "message": "hijacked", "sources": []},
                                keys=("blocks", "message")))
        assert reply_ui.reply_extras(TurnEvents()) == {"blocks": [1]}
        # A layer can't claim a core key, whatever it declares
        assert reply_ui.payload_keys() == frozenset({"blocks"})

    def test_empty_values_are_left_out(self):
        reply_ui.install(_layer({"blocks": []}))
        assert reply_ui.reply_extras(TurnEvents()) == {}

    def test_a_value_that_cannot_be_stored_leaves_the_reply_as_text(self):
        reply_ui.install(_layer({"blocks": [object()]}))
        assert reply_ui.reply_extras(TurnEvents()) == {}

    def test_a_restored_message_gives_back_the_layers_keys_only(self):
        from app.services.visitor_payload import visitor_attributes
        reply_ui.install(_layer(keys=("blocks",)))
        restored = visitor_attributes({"blocks": [1], "cards": [2], "transfer_reason": "note", "sources": []})
        assert restored == {"blocks": [1], "sources": []}

    def test_a_failing_layer_leaves_the_reply_as_text(self):
        layer = _layer()
        layer.reply_extras.side_effect = RuntimeError("boom")
        layer.add_shopify_tools.side_effect = RuntimeError("boom")
        reply_ui.install(layer)
        assert reply_ui.reply_extras(TurnEvents()) == {}
        reply_ui.add_shopify_tools(MagicMock())  # does not raise

    def test_no_events_means_nothing_to_draw(self):
        assert reply_ui.reply_extras(None) == {}

    def test_without_a_layer_a_reply_is_its_text(self):
        events = TurnEvents()
        events.add(TICKET_EVENT, {"number": "TKT-1", "status": "open"})
        assert reply_ui.installed() is False
        assert reply_ui.reply_extras(events) == {} and reply_ui.payload_keys() == frozenset()
        reply_ui.add_shopify_tools(MagicMock())  # nothing to add, does not raise

    def test_load_without_a_layer_module_is_quiet(self, monkeypatch):
        monkeypatch.setattr(reply_ui, "LAYER_MODULE", "app.no_such_package.chat_ui")
        error = MagicMock()
        monkeypatch.setattr(reply_ui.logger, "error", error)
        assert reply_ui.load() is False
        error.assert_not_called()

    def test_load_without_the_layers_package_is_quiet(self, monkeypatch):
        def missing(name, *args, **kwargs):
            raise ModuleNotFoundError("No module named 'app.enterprise'", name="app.enterprise")
        monkeypatch.setattr(reply_ui.importlib, "import_module", missing)
        error = MagicMock()
        monkeypatch.setattr(reply_ui.logger, "error", error)
        assert reply_ui.load() is False
        error.assert_not_called()

    def test_load_installs_the_layer_a_module_registers(self, monkeypatch):
        layer = MagicMock()
        module = types.ModuleType("cm_test_chat_ui")
        module.register = lambda: reply_ui.install(layer)
        monkeypatch.setitem(sys.modules, "cm_test_chat_ui", module)
        monkeypatch.setattr(reply_ui, "LAYER_MODULE", "cm_test_chat_ui")
        assert reply_ui.load() is True
        assert reply_ui.installed() and reply_ui._active() is layer

    def test_a_layer_that_fails_to_register_is_not_installed(self, monkeypatch):
        module = types.ModuleType("cm_test_broken_ui")
        module.register = MagicMock(side_effect=RuntimeError("boom"))
        monkeypatch.setitem(sys.modules, "cm_test_broken_ui", module)
        monkeypatch.setattr(reply_ui, "LAYER_MODULE", "cm_test_broken_ui")
        assert reply_ui.load() is False

    def test_a_broken_import_inside_the_layer_is_not_mistaken_for_its_absence(self, monkeypatch):
        def broken(name, *args, **kwargs):
            raise ModuleNotFoundError("No module named 'missing_dependency'", name="missing_dependency")
        monkeypatch.setattr(reply_ui.importlib, "import_module", broken)
        error = MagicMock()
        monkeypatch.setattr(reply_ui.logger, "error", error)
        assert reply_ui.load() is False
        error.assert_called_once()


class TestEmailProof:
    def test_an_installed_provider_answers(self):
        provider = MagicMock()
        provider.verified_email.return_value = "jane@acme.com"
        provider.available.return_value = True
        email_proof.install(provider)
        assert email_proof.verified_email("s1", "c1") == "jane@acme.com"
        provider.verified_email.assert_called_once_with("s1", "c1")
        assert email_proof.available() is True

    def test_without_any_provider_nothing_is_proven(self):
        assert email_proof.verified_email("s1") is None
        assert email_proof.available() is False
        assert email_proof.offer("s1") is False
        assert email_proof.email_key("jane@acme.com", "org") is None
        assert email_proof.accept_store_sign_in({}, {}) is False
        email_proof.forget("s1")  # does nothing, does not raise


class TestReplyPayload:
    def _response(self):
        return SimpleNamespace(message="Hi", transfer_to_human=False, end_chat=False, end_chat_reason=None,
                               end_chat_description=None, request_rating=False, sources=None,
                               shopify_output=None, quick_replies=None)

    def test_carries_what_the_layer_drew(self):
        agent = SimpleNamespace(last_bot_message_id="m1", last_handover=None,
                                last_ui_extras={"cards": [{"id": "c"}], "email_check": True})
        payload = reply_payload(self._response(), "s1", agent)
        assert payload["cards"] == [{"id": "c"}] and payload["email_check"] is True

    def test_a_layer_never_overwrites_the_reply(self):
        agent = SimpleNamespace(last_bot_message_id="m1", last_handover=None,
                                last_ui_extras={"message": "hijacked", "session_id": "other"})
        payload = reply_payload(self._response(), "s1", agent)
        assert payload["message"] == "Hi" and payload["session_id"] == "s1"


class TestVisitorLanguage:
    def test_keeps_the_browsers_order(self):
        assert preferred_languages(["fr-CA", " en "]) == ["fr-CA", "en"]

    def test_one_tag_alone(self):
        assert preferred_languages("de") == ["de"]

    @pytest.mark.parametrize("raw", [None, 42, {"a": 1}, [None, 3, "", "   "]])
    def test_anything_else_is_nothing(self, raw):
        assert preferred_languages(raw) == []

    def test_caps_how_many_and_how_long(self):
        assert len(preferred_languages(["en"] * 20)) == MAX_PREFERENCES
        assert preferred_languages(["x" * 200, "it"]) == ["it"]


class TestPageData:
    """What the layer gives the widget to start with."""

    @staticmethod
    def _read(page_data, db=None):
        reply_ui.install(SimpleNamespace(payload_keys=frozenset(), page_data=page_data))
        return reply_ui.page_data(db or MagicMock(), SimpleNamespace(id="agent"))

    def test_nothing_without_a_layer_or_from_one_that_has_none(self):
        assert reply_ui.page_data(MagicMock(), None) is None
        reply_ui.install(SimpleNamespace(payload_keys=frozenset()))
        assert reply_ui.page_data(MagicMock(), None) is None

    def test_gives_the_layers_data_as_json(self):
        assert self._read(lambda db, agent: {"window": {"agent": agent.id, "sizes": (1, 2)}}) == {
            "window": {"agent": "agent", "sizes": [1, 2]}}

    @pytest.mark.parametrize("data", [None, {}, {"when": object()}])
    def test_nothing_usable_is_none(self, data):
        assert self._read(lambda db, agent: data) is None

    def test_a_failed_query_leaves_the_requests_transaction_usable(self, db):
        def broken(session, agent):
            session.execute(text("SELECT * FROM no_such_table"))

        assert self._read(broken, db) is None
        assert db.execute(text("SELECT 1")).scalar() == 1


class TestWindowSize:
    """The size the layer opens the corner window at."""

    @staticmethod
    def _read(window_size):
        reply_ui.install(SimpleNamespace(payload_keys=frozenset(), window_size=window_size))
        return reply_ui.window_size(MagicMock(), SimpleNamespace(id="agent"))

    def test_the_usual_one_without_a_layer_or_from_one_that_has_none(self):
        assert reply_ui.window_size(MagicMock(), None) is None
        reply_ui.install(SimpleNamespace(payload_keys=frozenset()))
        assert reply_ui.window_size(MagicMock(), None) is None

    def test_gives_only_whole_pixels(self):
        assert self._read(lambda db, agent: {"width": 420.4, "height": "470", "colour": "red"}) == {
            "width": 420, "height": 470}

    @pytest.mark.parametrize("phone, given", [("sheet", {"phone": "sheet"}), ("drawer", {}), (None, {})])
    def test_a_phones_sheet_is_the_one_other_thing_it_says(self, phone, given):
        size = {"width": 420, "height": 470}
        assert self._read(lambda db, agent: {**size, "phone": phone}) == {**size, **given}

    @pytest.mark.parametrize("size", [None, {}, {"width": 420}, {"width": "wide", "height": 1}])
    def test_nothing_usable_is_the_usual_one(self, size):
        assert self._read(lambda db, agent: size) is None


class TestAboutProduct:
    """What the layer knows of the product a message is about."""

    def test_nothing_without_a_layer_or_from_one_that_cannot(self):
        assert reply_ui.about_product("a", "o", "mug", "s") == {}
        reply_ui.install(SimpleNamespace(payload_keys=frozenset()))
        assert reply_ui.about_product("a", "o", "mug", "s") == {}

    def test_gives_what_the_layer_says(self):
        about = {"title": "Mug", "note": "New glaze"}
        reply_ui.install(SimpleNamespace(about_product=lambda *ids: about if ids == ("a", "o", "mug", "s") else None))
        assert reply_ui.about_product("a", "o", "mug", "s") == about
        assert reply_ui.about_product("a", "o", "cap", "s") == {}

    def test_a_failure_is_nothing_known(self):
        reply_ui.install(SimpleNamespace(about_product=MagicMock(side_effect=RuntimeError("store down"))))
        assert reply_ui.about_product("a", "o", "mug", "s") == {}


class TestSuggestionRules:
    """The store's own say in what the assistant suggests."""

    def test_none_without_a_layer_or_from_one_that_cannot(self):
        assert reply_ui.suggestion_rules("a", "o") is None
        reply_ui.install(SimpleNamespace(payload_keys=frozenset()))
        assert reply_ui.suggestion_rules("a", "o") is None

    def test_gives_the_layers(self):
        rules = object()
        reply_ui.install(SimpleNamespace(suggestion_rules=lambda *ids: rules if ids == ("a", "o") else None))
        assert reply_ui.suggestion_rules("a", "o") is rules

    def test_a_failure_leaves_the_search_as_it_is(self):
        reply_ui.install(SimpleNamespace(suggestion_rules=MagicMock(side_effect=RuntimeError("down"))))
        assert reply_ui.suggestion_rules("a", "o") is None
