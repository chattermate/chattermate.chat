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

from unittest.mock import patch

import pytest

from app.core import local_model_hint as hint
from app.core.config import settings


@pytest.fixture(autouse=True)
def _fresh():
    hint._warned.clear()
    with patch.object(settings, "JSON_TOOL_OUTPUT_PROVIDERS", ""):
        yield


@pytest.mark.parametrize("base_url", [
    "http://localhost:11434/v1",
    "http://127.0.0.1:8080/v1",
    "http://host.docker.internal:11434/v1",
    "http://ollama:11434/v1",
    "http://192.168.1.20:1234/v1",
    "http://10.0.0.5/v1",
    "http://mac-mini.local:11434/v1",
    "http://[::1]:11434/v1",
])
def test_a_local_server_without_the_setting_gets_the_hint(base_url):
    message = hint.local_model_hint("OPENAI_COMPATIBLE", base_url)
    assert message and "JSON_TOOL_OUTPUT_PROVIDERS=OPENAI_COMPATIBLE" in message


@pytest.mark.parametrize("base_url", ["https://openrouter.ai/api/v1", "https://api.together.xyz/v1", None, ""])
def test_a_hosted_gateway_or_no_url_gets_none(base_url):
    assert hint.local_model_hint("OPENAI_COMPATIBLE", base_url) is None


def test_other_providers_get_none():
    assert hint.local_model_hint("OPENAI", "http://localhost:11434/v1") is None


def test_no_hint_once_the_setting_is_on():
    with patch.object(settings, "JSON_TOOL_OUTPUT_PROVIDERS", "openai_compatible"):
        assert hint.local_model_hint("OPENAI_COMPATIBLE", "http://localhost:11434/v1") is None


def test_the_warning_is_logged_once_per_base_url():
    with patch.object(hint.logger, "warning") as warning:
        for _ in range(3):
            hint.warn_if_local_model_needs_json_tool("openai_compatible", "http://localhost:11434/v1")
        hint.warn_if_local_model_needs_json_tool("OPENAI_COMPATIBLE", "http://ollama:11434/v1")
    assert warning.call_count == 2
