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

from app.core.config import settings
from app.services.confirm_text import fill_confirm_text

TERMS = "I accept the [terms]({{ctx.terms_url}}) & [privacy policy]({{ ctx.privacy_url }})."
UK = {"terms_url": "https://atoa.example/uk/terms", "privacy_url": "https://atoa.example/uk/privacy"}


def test_links_are_filled_from_the_page_context():
    assert fill_confirm_text(TERMS, UK) == (
        "I accept the [terms](https://atoa.example/uk/terms) & [privacy policy](https://atoa.example/uk/privacy).")


def test_each_page_gets_its_own_values():
    ireland = {"terms_url": "https://atoa.example/ie/terms", "privacy_url": "https://atoa.example/ie/privacy"}
    assert "/ie/terms" in fill_confirm_text(TERMS, ireland)


def test_a_value_inside_an_address():
    text = "Read the [terms]({{ctx.site}}/terms)."
    assert fill_confirm_text(text, {"site": "https://atoa.example/ie"}) == "Read the [terms](https://atoa.example/ie/terms)."


@pytest.mark.parametrize("context", [
    {},
    None,
    {"terms_url": None, "privacy_url": ""},
    {"terms_url": "javascript:alert(1)", "privacy_url": "data:text/html,x"},
    {"terms_url": "/terms", "privacy_url": "mailto:a@b.example"},
    {"terms_url": "https://", "privacy_url": "https://atoa.example/a b"},
    {"terms_url": "https://x.example/a)[b](javascript:alert(1)", "privacy_url": "https://x.example/<b>"},
])
def test_a_missing_or_unsafe_address_shows_the_words_without_the_link(context):
    assert fill_confirm_text(TERMS, context) == "I accept the terms & privacy policy."


def test_one_good_and_one_missing_link():
    assert fill_confirm_text(TERMS, {"terms_url": UK["terms_url"]}) == (
        "I accept the [terms](https://atoa.example/uk/terms) & privacy policy.")


def test_values_in_plain_text_are_filled():
    text = "I agree to pay {{ctx.amount}} to {{ctx.merchant}} today."
    assert fill_confirm_text(text, {"amount": 12.5, "merchant": "Atoa"}) == "I agree to pay 12.5 to Atoa today."
    assert fill_confirm_text("Verified: {{ctx.verified}}", {"verified": True}) == "Verified: true"
    # Spaces are kept as written (Markdown shows the run as one)
    assert fill_confirm_text(text, {"amount": 12.5}) == "I agree to pay 12.5 to  today."


def test_markdown_line_breaks_and_lists_survive():
    text = "I accept:  \n- the [terms]({{ctx.terms_url}})\n  - and its annex"
    assert fill_confirm_text(text, UK) == (
        "I accept:  \n- the [terms](https://atoa.example/uk/terms)\n  - and its annex")


@pytest.mark.parametrize("value", [
    "<img src=x onerror=alert(1)>",
    "[win](javascript:alert(1))",
    "x" * settings.ACTION_CONFIRM_TEXT_MAX_CHARS,
])
def test_a_text_value_that_fails_the_checks_is_left_out_and_the_links_kept(value):
    text = "I accept the [terms]({{ctx.terms_url}}), {{ctx.name}}."
    assert fill_confirm_text(text, {"terms_url": UK["terms_url"], "name": value}) == (
        "I accept the [terms](https://atoa.example/uk/terms), .")


def test_a_link_title_is_kept_and_its_link_falls_back_to_words():
    text = 'I accept the [terms]({{ctx.terms_url}} "Terms of service").'
    assert fill_confirm_text(text, UK) == 'I accept the [terms](https://atoa.example/uk/terms "Terms of service").'
    assert fill_confirm_text(text, {}) == "I accept the terms."


def test_an_image_falls_back_to_its_words():
    text = "![Atoa]({{ctx.logo}}) I accept."
    assert fill_confirm_text(text, {"logo": "https://atoa.example/logo.png"}) == (
        "![Atoa](https://atoa.example/logo.png) I accept.")
    assert fill_confirm_text(text, {}) == "Atoa I accept."


def test_a_value_cannot_bring_in_a_variable():
    text = "Hi {{ctx.name}}, accept the [terms]({{ctx.terms_url}})."
    context = {"name": "{{ctx.terms_url}}", "terms_url": "https://atoa.example/{{ctx.name}}/terms"}
    assert fill_confirm_text(text, context) == "Hi ctx.terms_url, accept the [terms](https://atoa.example/ctx.name/terms)."


def test_nothing_shown_when_even_the_bare_text_fails():
    # A reference link's address can't fall back to its words
    text = "[terms][1]\n\n[1]: {{ctx.terms_url}}"
    assert fill_confirm_text(text, {"terms_url": "javascript:alert(1)"}) is None
    assert fill_confirm_text(text, UK) == "[terms][1]\n\n[1]: https://atoa.example/uk/terms"


def test_the_visitor_never_sees_a_variable():
    filled = fill_confirm_text("Hi {{user.name}}, accept the [terms]({{ctx.terms_url}})", {"name": "Ann"})
    assert "{{" not in filled and "}}" not in filled


@pytest.mark.parametrize("text", [None, "", "I accept the [terms](https://example.com/terms).", "Keep  two  spaces"])
def test_text_without_values_is_sent_as_saved(text):
    assert fill_confirm_text(text, UK) == text
