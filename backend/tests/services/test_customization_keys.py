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

customization_metadata keys an installed extension owns: checked on save, and
served as the extension says. Without one a key is stored and served as written.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.widget import _visitor_customization
from app.models.agent import AgentCustomization, ChatStyle, WidgetPosition
from app.models.schemas.agent_customization import CustomizationCreate
from app.services import customization_keys, widget_bootstrap


class _Menu:
    """A made-up extension key: a list of names, served upper-cased, or not at all."""

    def __init__(self, served=True):
        self.served = served

    def validate(self, value):
        if not isinstance(value, list):
            raise ValueError("menu must be a list")
        return [str(name).strip() for name in value] or None

    def serve(self, db, agent, value):
        return [name.upper() for name in value] if self.served else None


class _Broken:
    def validate(self, value):
        return value

    def serve(self, db, agent, value):
        raise RuntimeError("down")


KEYS = {"menu": _Menu()}


class TestOnSave:
    def test_an_owned_key_is_cleaned(self):
        assert customization_keys.validate_metadata({"menu": [" a "], "other": 1}, KEYS) == {"menu": ["a"], "other": 1}

    def test_none_drops_it(self):
        assert customization_keys.validate_metadata({"menu": []}, KEYS) == {}

    def test_a_bad_value_is_refused(self):
        with pytest.raises(ValueError):
            customization_keys.validate_metadata({"menu": "a"}, KEYS)

    def test_without_an_extension_keys_are_kept_as_written(self):
        assert customization_keys.validate_metadata({"menu": "anything"}, {}) == {"menu": "anything"}

    def test_the_customization_save_checks_them(self):
        with patch.object(customization_keys, "_installed", KEYS):
            assert CustomizationCreate(customization_metadata={"menu": [" a "]}).customization_metadata == {"menu": ["a"]}
            with pytest.raises(ValidationError):
                CustomizationCreate(customization_metadata={"menu": "a"})


class _Apart(_Menu):
    saved_apart = True


class TestAKeyWithItsOwnEndpoint:
    KEYS = {"form": _Apart(), "menu": _Menu()}

    def _keep(self, stored, incoming):
        return customization_keys.keep_saved_apart(stored, incoming, self.KEYS)

    def test_a_save_of_the_rest_leaves_it_as_it_is(self):
        assert self._keep({"form": 1, "menu": 1}, {"form": 0, "menu": 2}) == {"form": 1, "menu": 2}
        assert self._keep({"form": 1}, None) == {"form": 1}
        assert self._keep({}, {"form": 0, "menu": 2}) == {"menu": 2}

    def test_nothing_else_is_touched(self):
        assert self._keep({"menu": 1}, {"other": 2}) == {"other": 2}
        assert self._keep(None, None) is None


class TestForVisitors:
    def test_served_as_the_extension_says(self):
        stored = {"menu": ["a"], "other": 1}
        assert customization_keys.for_visitors(MagicMock(), MagicMock(), stored, KEYS) == {"menu": ["A"], "other": 1}
        assert stored == {"menu": ["a"], "other": 1}

    def test_left_out_when_the_extension_serves_nothing(self):
        assert customization_keys.for_visitors(MagicMock(), MagicMock(), {"menu": ["a"]}, {"menu": _Menu(served=False)}) == {}

    def test_a_failing_extension_leaves_its_key_out(self):
        assert customization_keys.for_visitors(MagicMock(), MagicMock(), {"menu": ["a"], "x": 1}, {"menu": _Broken()}) == {"x": 1}

    def test_without_an_extension_served_as_written(self):
        assert customization_keys.for_visitors(MagicMock(), MagicMock(), {"menu": ["a"]}, {}) == {"menu": ["a"]}


class TestBothVisitorRoutes:
    def _agent(self):
        customization = AgentCustomization(chat_style=ChatStyle.CHATBOT, widget_position=WidgetPosition.FLOATING,
                                           customization_metadata={"menu": ["a"]})
        return SimpleNamespace(customization=customization, organization_id=uuid4(), answers_with_ai=True)

    def test_get_route(self):
        with patch("app.services.launcher.settings.S3_FILE_STORAGE", False), \
                patch.object(customization_keys, "_installed", KEYS):
            served = _visitor_customization(MagicMock(), self._agent()).model_dump()
        assert served["customization_metadata"]["menu"] == ["A"]

    @pytest.mark.asyncio
    async def test_bootstrap(self):
        with patch("app.services.launcher.settings.S3_FILE_STORAGE", False), \
                patch.object(customization_keys, "_installed", {"menu": _Menu(served=False)}):
            served = await widget_bootstrap._customization(MagicMock(), self._agent())
        assert "menu" not in served["customization_metadata"]
