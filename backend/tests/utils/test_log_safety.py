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

from pydantic import BaseModel, ValidationError

from app.utils.log_safety import error_outline, error_trace, provider_error

SAID = "please refund my order"


class _Reply(BaseModel):
    count: int


def _validation_error() -> ValidationError:
    try:
        _Reply(count=SAID)
    except ValidationError as error:
        return error


class TestErrorOutline:
    def test_names_the_field_and_the_reason(self):
        assert error_outline(_validation_error()) == "ValidationError: count (int_parsing)"

    def test_any_other_error_is_named_only(self):
        assert error_outline(ValueError(SAID)) == "ValueError"


class TestProviderError:
    def test_keeps_the_providers_words(self):
        assert provider_error(RuntimeError("rate limit reached")) == "rate limit reached"

    def test_hides_the_reply_it_repeats(self):
        logged = provider_error(RuntimeError(f'{{"code": "tool_use_failed", "failed_generation": "{SAID}"}}'))
        assert "tool_use_failed" in logged
        assert SAID not in logged

    def test_a_validation_error_is_outlined(self):
        assert SAID not in provider_error(_validation_error())


def test_the_trace_shows_where_but_not_what():
    try:
        raise ValueError("".join(["please ", "refund"]))
    except ValueError as error:
        trace = error_trace(error)
    assert "test_the_trace_shows_where_but_not_what" in trace
    assert "please refund" not in trace
