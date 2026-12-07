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

Where an inbound email goes: the forwarding test, Gmail's confirmation code,
echoes and loops, and customer mail.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from sqlalchemy import update

from app.channels.email import build_inbound
from app.channels.email_control import CHECKS_PER_HOUR, CheckRateLimited, check_message, start_check
from app.channels.email_gmail_confirm import (
    ALERT_KIND, GMAIL_FORWARDING_SENDER, confirm_gmail_forwarding, current_forward_code, gmail_confirm_link,
    gmail_forwarding_code,
)
from app.services.ops_alert import alert_ops
from app.channels.email_inbound import Outcome, deliver
from app.channels.email_state import (
    CHECK, FORWARD_ADDRESS, FORWARD_CODE, HINT, HINT_ADDRESS_TAKEN, HINT_SENDER_REWRITTEN,
    INBOUND_MODE, LAST_INBOUND_AT, MODE_HOSTED, STATE_RECEIVING, STATE_WAITING, VERIFIED_AT, inbound_state,
)
from app.core.config import settings
from app.models.channels import ChannelAccount
from app.models.organization import Organization
from app.repositories.channels import ChannelAccountRepository

ADDRESS = "support@acme.com"
FORWARD = "acme-abcdefghij@in.example.chat"


@pytest.fixture
def account(db, test_organization):
    return ChannelAccountRepository(db).create_account(
        organization_id=test_organization.id, channel_type="email", external_account_id=ADDRESS,
        credentials={}, display_name="Acme Support",
        settings={INBOUND_MODE: MODE_HOSTED, FORWARD_ADDRESS: FORWARD}, address_verified=False)


@pytest.fixture
def other_org(db):
    org = Organization(name="Other", domain="other.test", timezone="UTC")
    db.add(org)
    db.commit()
    return org


def mail(sender="ada@example.com", subject="Help", text="Where is my order?", **profile):
    inbound = build_inbound(sender, "Ada", subject, text, "<m@x>")
    inbound.profile.update(profile)
    return inbound


def run(db, account, inbound, **kwargs):
    schedule = MagicMock()
    with patch("app.channels.email_inbound.is_duplicate_message", return_value=False):
        outcome = deliver(db, account, inbound, schedule, **kwargs)
    return outcome, schedule


def gmail_page(db, account, page_text, result_text, alert=None, link=None, redirect_to=None):
    """Run confirm_gmail_forwarding against a fake Gmail; the methods it used.
    With redirect_to, the link itself answers with a redirect there (as
    mail-settings.google.com does) and `seen` also carries each request's URL."""
    seen = []
    link = link or TestGmailConfirmation.LINK

    def handler(request):
        if redirect_to:
            seen.append((request.method, str(request.url)))
            if str(request.url) == link:
                return httpx.Response(302, headers={"location": redirect_to})
        else:
            seen.append(request.method)
        return httpx.Response(200, text=page_text if request.method == "GET" else result_text)

    real = httpx.AsyncClient
    with patch("app.channels.email_gmail_confirm.httpx.AsyncClient",
               lambda **kw: real(transport=httpx.MockTransport(handler), **kw)), \
            patch("app.channels.email_gmail_confirm.session_off_loop", AsyncMock(return_value=db)), \
            patch("app.channels.email_gmail_confirm.close_session"), \
            patch("app.channels.email_gmail_confirm.alert_ops", alert or AsyncMock()):
        asyncio.run(confirm_gmail_forwarding(account.id, link, FORWARD))
    return seen


class CountingRedis:
    """Just enough Redis for an INCR + EXPIRE pipeline."""

    def __init__(self):
        self.counts = {}

    def pipeline(self):
        return self

    def incr(self, key):
        self.counts[key] = self.counts.get(key, 0) + 1
        self._last = self.counts[key]

    def expire(self, key, ttl):
        pass

    def execute(self):
        return [self._last, True]


def token_of(message) -> str:
    return message["X-ChatterMate-Check"]


class TestForwardingTest:
    def test_round_trip_marks_receiving_and_proves_the_address(self, db, account):
        token, _ = start_check(db, account)
        assert inbound_state(account) == STATE_WAITING
        outcome, schedule = run(db, account, mail(sender=settings.FROM_EMAIL, subject=f"Test {token}"),
                                sender_authenticated=True)
        assert outcome == Outcome.CONTROL
        schedule.assert_not_called()  # never answered
        assert account.settings[VERIFIED_AT] and CHECK not in account.settings
        assert account.address_verified is True
        assert inbound_state(account) == STATE_RECEIVING

    def test_token_found_in_header_or_body(self, db, account):
        token, _ = start_check(db, account)
        outcome, _ = run(db, account, mail(subject="Fwd: something", text=f"Test code: {token}"))
        assert outcome == Outcome.CONTROL and account.address_verified is True

    def test_stale_token_is_swallowed_without_proving(self, db, account):
        token, _ = start_check(db, account)
        account.settings = {**account.settings, CHECK: {**account.settings[CHECK], "expires_at":
                            (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()}}
        db.commit()
        outcome, schedule = run(db, account, mail(subject=f"Test {token}"))
        assert outcome == Outcome.CONTROL and account.address_verified is False
        schedule.assert_not_called()

    def test_a_guessed_token_proves_nothing(self, db, account):
        start_check(db, account)
        outcome, _ = run(db, account, mail(subject="Test cm-check-AAAAAAAAAAAAAAAAAAAAAA"))
        assert outcome == Outcome.CONTROL and account.address_verified is False

    def test_rate_limited(self, db, account):
        for _ in range(CHECKS_PER_HOUR):
            start_check(db, account)
        with pytest.raises(CheckRateLimited):
            start_check(db, account)

    def test_organization_cap_across_inboxes(self, db, account, test_organization):
        second = ChannelAccountRepository(db).create_account(
            organization_id=test_organization.id, channel_type="email", external_account_id="b@acme.com",
            credentials={})
        with patch("app.channels.email_control.get_redis", return_value=CountingRedis()), \
             patch("app.channels.email_control.CHECKS_PER_ORG_PER_HOUR", 3):
            for inbox in (account, account, second):
                start_check(db, inbox)
            with pytest.raises(CheckRateLimited):
                start_check(db, second)

    def test_a_stale_copy_does_not_undo_a_concurrent_update(self, db, account):
        """Mail arriving while a test is recorded: both updates land."""
        db.execute(update(ChannelAccount).where(ChannelAccount.id == account.id)
                   .values(settings={**account.settings, LAST_INBOUND_AT: "2026-12-03T10:00:00+00:00"})
                   .execution_options(synchronize_session=False))
        assert LAST_INBOUND_AT not in account.settings
        ChannelAccountRepository(db).update_settings(account, {HINT: HINT_ADDRESS_TAKEN})
        assert account.settings[LAST_INBOUND_AT] and account.settings[HINT] == HINT_ADDRESS_TAKEN

    def test_address_proven_by_another_org_first(self, db, account, other_org):
        ChannelAccountRepository(db).create_account(
            organization_id=other_org.id, channel_type="email", external_account_id=ADDRESS,
            credentials={}, address_verified=True)
        token, _ = start_check(db, account)
        run(db, account, mail(subject=f"Test {token}"))
        db.refresh(account)
        assert account.address_verified is False
        assert account.settings[HINT] == HINT_ADDRESS_TAKEN

    def test_test_email_is_fixed_and_from_the_platform(self):
        message = check_message(ADDRESS, "cm-check-xyz")
        assert message["To"] == ADDRESS and "cm-check-xyz" in message["Subject"]
        assert settings.FROM_EMAIL in message["From"] and token_of(message) == "cm-check-xyz"
        sender_domain = settings.FROM_EMAIL.rpartition("@")[2]
        assert message["Date"] and message["Message-ID"].endswith(f"@{sender_domain}>")


class TestGmailConfirmation:
    SUBJECT = "(#123456789) Gmail Forwarding Confirmation - Receive Mail from shop@gmail.com"

    def test_code_kept_when_google_is_proven(self, db, account):
        outcome, schedule = run(db, account, mail(sender=GMAIL_FORWARDING_SENDER, subject=self.SUBJECT),
                                sender_authenticated=True)
        assert outcome == Outcome.CONTROL
        schedule.assert_not_called()
        assert current_forward_code(account)["code"] == "123456789"

    def test_forged_confirmation_shows_no_code(self, db, account):
        outcome, _ = run(db, account, mail(sender=GMAIL_FORWARDING_SENDER, subject=self.SUBJECT),
                         sender_authenticated=False)
        assert outcome == Outcome.CONTROL and FORWARD_CODE not in account.settings

    def test_code_from_body(self):
        assert gmail_forwarding_code("Gmail Forwarding Confirmation", "Confirmation code: 987654321") == "987654321"

    # Gmail's current email: no code, a link to confirm and one to cancel
    LINK = "https://mail.google.com/mail/vf-%5BANGjdJ-abc_DEF%5D-APoJow-9Xyz"
    LINK_EMAIL = (f"{ADDRESS} has requested to automatically forward mail to your email\n"
                  "address x@in.example.com.\nplease click the link below to confirm the request:\n"
                  f"{LINK}\n\nclick this link to cancel this verification:\n"
                  "https://mail.google.com/mail/uf-%5BANGjdJ-zzz%5D-APoJow-cancel\n"
                  "visit: https://support.google.com/mail/answer/184973")

    def test_confirm_link_kept_when_there_is_no_code(self, db, account):
        outcome, _ = run(db, account, mail(sender=GMAIL_FORWARDING_SENDER,
                                           subject="(Gmail Forwarding Confirmation - Receive Mail from shop@gmail.com",
                                           text=self.LINK_EMAIL), sender_authenticated=True)
        assert outcome == Outcome.CONTROL
        shown = current_forward_code(account)
        assert shown["confirm_url"] == self.LINK and shown["code"] is None

    def test_only_googles_confirm_link_is_taken(self):
        assert gmail_confirm_link(self.LINK_EMAIL) == self.LINK
        for text in ("https://mail.google.com/mail/uf-%5Bcancel%5D", "https://evil.example/mail/vf-%5Bx%5D",
                     "https://mail.google.com.evil.example/mail/vf-x", "http://mail.google.com/mail/vf-x"):
            assert gmail_confirm_link(text) is None

    def test_forged_confirmation_shows_no_link(self, db, account):
        run(db, account, mail(sender=GMAIL_FORWARDING_SENDER, subject="Gmail Forwarding Confirmation",
                              text=self.LINK_EMAIL), sender_authenticated=False)
        assert FORWARD_CODE not in (account.settings or {})

    def test_link_is_confirmed_for_the_user(self, db, account):
        _, schedule = run(db, account, mail(sender=GMAIL_FORWARDING_SENDER, subject="Gmail Forwarding Confirmation",
                                            text=self.LINK_EMAIL), sender_authenticated=True)
        schedule.assert_called_once_with(confirm_gmail_forwarding, account.id, self.LINK, FORWARD)
        posted = gmail_page(db, account, f"Please confirm forwarding mail of shop@gmail.com to {FORWARD}.",
                            f"Confirmation Success! shop@gmail.com may now forward mail to {FORWARD}.")
        assert posted == ["GET", "POST"]
        db.refresh(account)
        assert current_forward_code(account)["confirmed_at"]

    def test_another_mailbox_asking_is_left_for_the_user(self, db, account):
        # Anyone can point their Gmail at a forwarding address: only the inbox's own is confirmed
        for asker in ("someone@gmail.com", f"x{ADDRESS}", f"{ADDRESS}.evil.example"):
            text = self.LINK_EMAIL.replace(f"{ADDRESS} has", f"{asker} has")
            _, schedule = run(db, account, mail(sender=GMAIL_FORWARDING_SENDER,
                                                subject=f"(Gmail Forwarding Confirmation - Receive Mail from {asker}",
                                                text=text), sender_authenticated=True)
            schedule.assert_not_called()
            assert current_forward_code(account)["confirm_url"] == self.LINK

    def test_the_inbox_named_in_the_subject_is_enough(self, db, account):
        text = self.LINK_EMAIL.replace(f"{ADDRESS} has", "Your mailbox has")
        subject = f"(Gmail Forwarding Confirmation - Receive Mail from {ADDRESS.upper()}"
        _, schedule = run(db, account, mail(sender=GMAIL_FORWARDING_SENDER, subject=subject, text=text),
                          sender_authenticated=True)
        schedule.assert_called_once_with(confirm_gmail_forwarding, account.id, self.LINK, FORWARD)

    SETTINGS_LINK = "https://mail-settings.google.com/mail/vf-%5BANGjdJ-abc_DEF%5D-APoJow-9Xyz"

    def test_a_link_that_redirects_within_google_is_confirmed(self, db, account):
        # Gmail's real link is on mail-settings.google.com and redirects to
        # the confirm page on mail.google.com; the form posts back there.
        run(db, account, mail(sender=GMAIL_FORWARDING_SENDER, subject="Gmail Forwarding Confirmation",
                              text=self.LINK_EMAIL.replace(self.LINK, self.SETTINGS_LINK)),
            sender_authenticated=True)
        assert current_forward_code(account)["confirm_url"] == self.SETTINGS_LINK
        seen = gmail_page(db, account, f"Please confirm forwarding mail of shop@gmail.com to {FORWARD}.",
                          f"Confirmation Success! shop@gmail.com may now forward mail to {FORWARD}.",
                          link=self.SETTINGS_LINK, redirect_to=self.LINK)
        assert seen == [("GET", self.SETTINGS_LINK), ("GET", self.LINK), ("POST", self.LINK)]
        db.refresh(account)
        assert current_forward_code(account)["confirmed_at"]

    @pytest.mark.parametrize("target", ["https://evil.example/mail/vf-x", "http://mail.google.com/mail/vf-x",
                                        "https://mail.google.com.evil.example/vf-x"])
    def test_a_redirect_off_google_is_not_followed(self, db, account, target):
        alert = AsyncMock()
        seen = gmail_page(db, account, f"Please confirm forwarding mail of shop@gmail.com to {FORWARD}.",
                          "Confirmation Success!", alert, link=self.SETTINGS_LINK, redirect_to=target)
        assert seen == [("GET", self.SETTINGS_LINK)]
        assert alert.await_args.args[0] == ALERT_KIND

    @pytest.mark.parametrize("page,result", [
        ("Please confirm forwarding mail of shop@gmail.com to someone-else@example.com.", "Confirmation Success!"),
        (f"Please confirm forwarding mail of shop@gmail.com to {FORWARD}.", "Something went wrong"),
    ])
    def test_link_left_for_the_user_when_gmail_doesnt_confirm(self, db, account, page, result):
        run(db, account, mail(sender=GMAIL_FORWARDING_SENDER, subject="Gmail Forwarding Confirmation",
                              text=self.LINK_EMAIL), sender_authenticated=True)
        alert = AsyncMock()
        gmail_page(db, account, page, result, alert)
        db.refresh(account)
        shown = current_forward_code(account)
        assert shown["confirm_url"] == self.LINK and not shown.get("confirmed_at")
        assert alert.await_args.args[0] == ALERT_KIND

    def test_an_unknown_confirmation_is_shown_as_it_came_and_alerted(self, db, account):
        text = "Gmail now wants you to tap Yes on your phone."
        outcome, schedule = run(db, account, mail(sender=GMAIL_FORWARDING_SENDER, subject="Gmail Forwarding Confirmation",
                                                  text=text), sender_authenticated=True)
        assert outcome == Outcome.CONTROL
        shown = current_forward_code(account)
        assert shown["message"] == text and not shown["code"] and not shown["confirm_url"]
        assert schedule.call_args.args[:2] == (alert_ops, ALERT_KIND)

    def test_a_known_confirmation_keeps_no_copy_of_the_email(self, db, account):
        run(db, account, mail(sender=GMAIL_FORWARDING_SENDER, subject=self.SUBJECT), sender_authenticated=True)
        assert "message" not in current_forward_code(account)

    def test_code_hidden_once_receiving_or_old(self, db, account):
        run(db, account, mail(sender=GMAIL_FORWARDING_SENDER, subject=self.SUBJECT), sender_authenticated=True)
        old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        account.settings = {**account.settings, FORWARD_CODE: {**account.settings[FORWARD_CODE], "received_at": old}}
        assert current_forward_code(account) is None
        account.settings = {**account.settings, VERIFIED_AT: old}
        assert current_forward_code(account) is None


class TestCustomerMail:
    def test_customer_mail_goes_to_the_agent(self, db, account):
        outcome, schedule = run(db, account, mail())
        assert outcome == Outcome.DELIVERED
        assert schedule.call_args.args[1] == account.id
        assert account.settings[LAST_INBOUND_AT]

    def test_outlook_forward_rule_is_noticed(self, db, account):
        outcome, schedule = run(db, account, mail(sender=ADDRESS, subject="FW: Where is my order?"))
        assert outcome == Outcome.DROPPED
        schedule.assert_not_called()
        assert account.settings[HINT] == HINT_SENDER_REWRITTEN
        # Customers' mail is lost this way: the inbox isn't receiving
        assert inbound_state(account) == STATE_WAITING

    def test_own_echo_is_dropped_quietly(self, db, account):
        outcome, _ = run(db, account, mail(sender=ADDRESS, subject="Re: Help"))
        assert outcome == Outcome.DROPPED and HINT not in account.settings

    @pytest.mark.parametrize("sender", [FORWARD, settings.FROM_EMAIL])
    def test_our_own_addresses_are_never_answered(self, db, account, sender):
        assert run(db, account, mail(sender=sender))[0] == Outcome.DROPPED

    def test_machine_mail_is_dropped(self, db, account):
        assert run(db, account, mail(), auto_generated=True)[0] == Outcome.DROPPED

    def test_forged_mail_is_never_answered(self, db, account):
        outcome, schedule = run(db, account, mail(subject="Re: [TKT-1] Cancel my order"),
                                sender_authenticated=False, forged=True)
        assert outcome == Outcome.DROPPED
        schedule.assert_not_called()
        assert LAST_INBOUND_AT not in account.settings

    def test_forged_sender_still_carries_a_test_back(self, db, account):
        token, _ = start_check(db, account)
        outcome, _ = run(db, account, mail(subject=f"Test {token}"), sender_authenticated=False, forged=True)
        assert outcome == Outcome.CONTROL and account.address_verified is True

    def test_verdict_rides_on_the_profile(self, db, account):
        inbound = mail()
        run(db, account, inbound, sender_authenticated=False)
        assert inbound.profile["sender_authenticated"] is False


def test_a_display_name_cannot_add_headers():
    from email.message import EmailMessage
    from app.channels.email import set_sender

    message = EmailMessage()
    set_sender(message, {"from_name": "Acme\r\nBcc: victim@example.com", "from_email": FORWARD})
    assert "\n" not in str(message["From"]) and message["Bcc"] is None
    assert str(message["From"]).endswith(f"<{FORWARD}>")
