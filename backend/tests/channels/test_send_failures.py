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

from app.channels.send_failures import (
    CONVERSATION_ROUTING_URL, MESSAGE, NUMBER, advice_for_failure, code_from, meta_text, most_specific_code,
    plain_failure,
)


@pytest.mark.parametrize("reason, code, scope, words", [
    # The Marcos Antequera case: Meta's test number and an unlisted customer
    ("(#131030) Recipient phone number not in allowed list", None, NUMBER, "test number"),
    ("Message failed to send because more than 24 hours have passed", "131047", MESSAGE, "24 hours"),
    ("Message undeliverable", "131026", MESSAGE, "couldn't deliver"),
    ("This message was not delivered to maintain healthy ecosystem engagement.", "131049", MESSAGE, "marketing"),
    ("(#130429) Rate limit hit", None, MESSAGE, "too quickly"),
    ("(#131056) (Business Account, Consumer Account) pair rate limit hit", None, MESSAGE, "short time"),
    ("(#132001) Template name does not exist in the translation", None, MESSAGE, "can't find this template"),
    ("(#132000) Number of parameters does not match", None, MESSAGE, "variables"),
    ("(#132015) Template is paused", None, MESSAGE, "paused"),
    ("(#132999) Something about templates", None, MESSAGE, "rejected the template"),
    ("Error validating access token: Session has expired", "190", NUMBER, "Reconnect"),
    ("(#10) Application does not have permission for this action", None, NUMBER, "permission"),
    ("(#200) Permissions error", None, NUMBER, "permission"),
    ("Business account has been locked.", "131031", NUMBER, "locked"),
    ("There is an error with the payment method.", "141006", NUMBER, "payment method"),
])
def test_each_meta_code_gets_plain_advice(reason, code, scope, words):
    advice = advice_for_failure(reason, code)
    assert advice.scope == scope
    assert words.lower() in f"{advice.reason} {advice.fix}".lower()
    assert advice.fix  # never a reason without a fix
    assert advice.code == code_from(reason, code)


def test_the_code_comes_from_meta_text_when_not_given():
    assert code_from("(#131030) Recipient phone number not in allowed list") == "131030"
    assert code_from("no code here") is None
    assert code_from("(#1) ignored", 131047) == "131047"


def test_an_unknown_error_shows_meta_own_words():
    advice = advice_for_failure("(#999999) Something new Meta invented")
    assert advice.reason == "Something new Meta invented"
    assert advice.scope == MESSAGE and "again" in advice.fix


def test_our_own_reasons():
    window = advice_for_failure("window_expired", can_template=True)
    assert "template" in window.fix and window.scope == MESSAGE
    assert "writes" in advice_for_failure("window_expired").fix  # Messenger: wait for them
    assert advice_for_failure("account_inactive").scope == NUMBER
    generic = advice_for_failure("send_failed")
    assert generic.reason == "The message couldn't be delivered."
    assert meta_text("send_failed") is None


def test_messenger_closed_window_is_not_a_permission_problem():
    advice = advice_for_failure("(#10) This message is sent outside of allowed window.")
    assert advice.scope == MESSAGE and "24 hours" in advice.reason


def test_plain_failure_is_reason_then_fix():
    assert plain_failure("(#131030) Recipient phone number not in allowed list").startswith(
        "This is a Meta test number")


def test_advice_serialises_for_the_inbox():
    data = advice_for_failure("(#131030) x").to_dict()
    assert set(data) == {"reason", "fix", "scope", "code", "help_url", "help_label", "action_label", "action_url"}


def test_a_test_number_leads_with_connecting_your_own():
    advice = advice_for_failure("(#131030) Recipient phone number not in allowed list")
    assert advice.fix.startswith("Connect your own WhatsApp number")
    assert (advice.action_label, advice.action_url) == (
        "Connect your number", "/settings/integrations?connect=whatsapp")
    assert (advice.help_label, advice.help_url) == (
        "Open Meta test list", "https://developers.facebook.com/apps/")


VEUR_ERROR = ("The user must be an administrator, editor, or moderator of the page in order to impersonate it. "
              "If the page business requires Two Factor Authentication, the user also needs to enable "
              "Two Factor Authentication.")


@pytest.mark.parametrize("code", ["190", None])
def test_a_lost_page_role_says_a_page_admin_must_reconnect(code):
    advice = advice_for_failure(VEUR_ERROR, code, auth_failed=True)
    assert advice.scope == NUMBER
    assert "Facebook account" in advice.reason and "Page admin" in advice.fix and "two-factor" in advice.fix
    assert (advice.action_label, advice.action_url) == ("Reconnect", "/settings/integrations")
    assert advice.help_url == ""  # the WhatsApp guide would not help


@pytest.mark.parametrize("reason, code", [("Unauthorized", None), ("invalid_auth", None), ("Authentication Error", "0")])
def test_refused_credentials_on_any_channel_say_reconnect(reason, code):
    advice = advice_for_failure(reason, code, auth_failed=True)
    assert advice.scope == NUMBER and "Reconnect" in advice.fix
    assert advice.reason == "This channel stopped accepting ChatterMate's access."


# Meta's own words come in the Page's language: only the subcode tells these apart
@pytest.mark.parametrize("code, subcode, words", [
    (10, 2018300, "Another app"),
    (100, 2534037, "Another app"),
    (10, 2018278, "24 hours"),
    (10, 2018065, "24 hours"),
    (10, 2534022, "24 hours"),
    (10, 2018108, "isn't available on Messenger"),
])
def test_messenger_subcodes_say_which_problem_it_was(code, subcode, words):
    advice = advice_for_failure("(#10) لم يتم إرسال الرسالة", most_specific_code(code, subcode))
    assert words in advice.reason and advice.scope == MESSAGE
    assert "Reconnect" not in advice.fix
    assert advice.code == str(subcode)


def test_a_chat_another_app_has_points_at_the_page_settings():
    advice = advice_for_failure("(#10) refused", "2018300")
    assert "default app" in advice.fix
    assert (advice.action_label, advice.action_url) == ("Open Page settings", CONVERSATION_ROUTING_URL)
    assert advice.help_url == ""  # the WhatsApp guide would not help


@pytest.mark.parametrize("code, subcode, kept", [
    (190, 463, "190"),       # a subcode we have no advice for: the code explains it
    (10, None, "10"),
    (None, None, None),
])
def test_other_subcodes_leave_the_code_in_place(code, subcode, kept):
    assert most_specific_code(code, subcode) == kept
