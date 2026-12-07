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

The platform's second SMTP relay: it sends what the main relay did not take,
and never what the main relay did, over real SMTP conversations.
"""

import smtplib
import socket
from email.message import EmailMessage

import pytest

from app.channels import email as email_channel
from app.channels import smtp_failover
from app.channels.email import (
    SES_CONFIGURATION_SET_HEADER, fallback_smtp_config, inbox_smtp_config, open_smtp, platform_smtp_config,
)
from app.core.config import settings
from app.services.ticket_email import send_smtp
from tests.channels.fake_smtp_server import FakeSMTPServer


@pytest.fixture(autouse=True)
def fresh_health():
    smtp_failover.main_relay_health.took_a_message()
    yield
    smtp_failover.main_relay_health.took_a_message()


@pytest.fixture
def servers():
    made = []

    def make(**kwargs):
        server = FakeSMTPServer(**kwargs)
        made.append(server)
        return server
    yield make
    for server in made:
        server.close()


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(smtp_failover, "monotonic", lambda: now[0])
    return now


def unused_port() -> int:
    """A port nothing listens on."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def message(subject="Hello", to="customer@example.org"):
    msg = EmailMessage()
    msg["From"] = "assistant@example.com"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content("Body of the email")
    return msg


def pair(main, fallback, cooldown=300, **fallback_extra):
    """A platform-style config: `main`'s relay with `fallback` behind it."""
    return {**main.config(), "fallback": fallback.config(**fallback_extra), "fallback_cooldown_seconds": cooldown}


def send(cfg, msg=None, **kwargs):
    with open_smtp(cfg) as smtp:
        return smtp.send_message(msg or message(), **kwargs)


def subjects(server):
    return [line for body in server.messages for line in body.splitlines() if line.startswith("Subject:")]


# --- the main relay takes it ------------------------------------------------

def test_main_relay_takes_the_message_and_the_fallback_is_never_touched(servers):
    main, fallback = servers(), servers()
    send(pair(main, fallback))
    assert len(main.messages) == 1
    assert fallback.connections == 0 and fallback.messages == []


def test_without_a_fallback_open_smtp_is_the_plain_session(servers):
    main = servers()
    smtp = open_smtp(main.config())
    assert isinstance(smtp, smtplib.SMTP)
    smtp.quit()


def test_a_recipient_refused_for_good_is_not_retried(servers):
    main, fallback = servers(replies={"rcpt": "550 no such mailbox"}), servers()
    with pytest.raises(smtplib.SMTPRecipientsRefused):
        send(pair(main, fallback))
    assert fallback.connections == 0 and fallback.messages == []


# --- the main relay does not take it: the fallback sends it exactly once ----

@pytest.mark.parametrize("step,reply", [
    ("mail", "452 daily sending limit reached"),
    ("mail", "554 sender not allowed"),
    ("rcpt", "451 try again later"),
    ("data", "452 insufficient storage"),
    ("end", "452 daily sending limit reached"),
    ("end", "554 rejected"),
])
def test_a_refusal_at_any_step_goes_out_through_the_fallback(servers, step, reply):
    main, fallback = servers(replies={step: reply}), servers()
    send(pair(main, fallback))
    assert main.messages == []
    assert subjects(fallback) == ["Subject: Hello"]


def test_a_refused_login_goes_out_through_the_fallback(servers):
    main, fallback = servers(replies={"auth": "535 bad credentials"}), servers()
    send(pair(main, fallback, ) | {"username": "user", "password": "pass"})
    assert main.messages == [] and len(fallback.messages) == 1


def test_an_unreachable_main_relay_goes_out_through_the_fallback(servers):
    fallback = servers()
    cfg = {**fallback.config(port=unused_port()), "fallback": fallback.config(), "fallback_cooldown_seconds": 300}
    send(cfg)
    assert len(fallback.messages) == 1


def test_the_main_relay_dropping_before_the_body_goes_out_through_the_fallback(servers):
    main, fallback = servers(drop_at="rcpt"), servers()
    send(pair(main, fallback))
    assert main.messages == [] and len(fallback.messages) == 1


def test_a_connection_lost_while_the_body_is_going_out_is_not_retried(servers):
    # The relay may have taken it: a second copy through the fallback could duplicate it
    main, fallback = servers(drop_at="end"), servers()
    with pytest.raises(smtplib.SMTPException):
        send(pair(main, fallback))
    assert fallback.connections == 0 and fallback.messages == []


def test_a_connection_lost_at_the_data_command_goes_out_through_the_fallback(servers):
    # The relay never answered DATA, so it never had the message
    main, fallback = servers(drop_at="data"), servers()
    send(pair(main, fallback))
    assert main.messages == [] and len(fallback.messages) == 1


def test_a_permanent_refusal_does_not_hide_the_other_relays_try_later(servers):
    # Main's login is refused for good, the fallback is only busy: the caller should retry, not give up
    main = servers(replies={"auth": "535 bad login"})
    fallback = servers(replies={"mail": "452 throttled"})
    with pytest.raises(smtplib.SMTPSenderRefused) as raised:
        send({**main.config(username="u", password="p"), "fallback": fallback.config(),
              "fallback_cooldown_seconds": 300})
    assert raised.value.smtp_code == 452


def test_a_permanent_refusal_from_both_relays_raises_the_first(servers):
    main = servers(replies={"mail": "554 not allowed"})
    fallback = servers(replies={"mail": "550 blocked"})
    with pytest.raises(smtplib.SMTPSenderRefused) as raised:
        send(pair(main, fallback))
    assert raised.value.smtp_code == 554


def test_a_message_the_relay_cannot_carry_is_neither_retried_nor_held_against_it():
    error = smtplib.SMTPNotSupportedError("SMTPUTF8 not supported")
    assert smtp_failover.not_taken(error, body_started=False) is False


def test_a_relay_whose_login_is_refused_has_its_connection_closed(servers, monkeypatch):
    closed = []
    original = smtplib.SMTP.close
    monkeypatch.setattr(smtplib.SMTP, "close", lambda self: (closed.append(True), original(self))[1])
    refusing = servers(replies={"auth": "535 bad login"})
    with pytest.raises(smtplib.SMTPAuthenticationError):
        open_smtp(refusing.config(username="u", password="p"))
    assert closed


def test_when_both_relays_refuse_the_main_relays_refusal_is_raised(servers):
    # A 4xx from the main relay is the "try later" its callers act on
    main = servers(replies={"mail": "452 daily limit"})
    fallback = servers(replies={"mail": "554 not allowed"})
    with pytest.raises(smtplib.SMTPSenderRefused) as raised:
        send(pair(main, fallback))
    assert raised.value.smtp_code == 452
    assert main.messages == [] and fallback.messages == []


def test_a_refusal_then_an_unreachable_fallback_still_raises_the_refusal(servers):
    main = servers(replies={"mail": "452 daily limit"})
    cfg = {**main.config(), "fallback": {**main.config(), "port": unused_port(), "username": "", "password": ""},
           "fallback_cooldown_seconds": 300}
    with pytest.raises(smtplib.SMTPSenderRefused) as raised:
        send(cfg)
    assert raised.value.smtp_code == 452


def test_an_unreachable_main_relay_then_a_refusing_fallback_raises_the_fallbacks_refusal(servers):
    fallback = servers(replies={"mail": "451 busy"})
    cfg = {**fallback.config(port=unused_port()), "fallback": fallback.config(), "fallback_cooldown_seconds": 300}
    with pytest.raises(smtplib.SMTPSenderRefused) as raised:
        send(cfg)
    assert raised.value.smtp_code == 451


def test_when_both_relays_are_unreachable_the_error_is_raised(servers):
    dead = {"host": "127.0.0.1", "port": unused_port(), "username": "", "password": "",
            "from_email": "assistant@example.com", "use_ssl": False}
    with pytest.raises(OSError):
        send({**dead, "fallback": dead})


def test_the_fallback_adds_its_headers_to_its_own_copy_only(servers):
    main = servers(replies={"mail": "452 daily limit"})
    fallback = servers()
    original = message()
    send(pair(main, fallback, headers={SES_CONFIGURATION_SET_HEADER: "platform-mail"}), original)
    assert f"{SES_CONFIGURATION_SET_HEADER}: platform-mail" in fallback.messages[0]
    assert SES_CONFIGURATION_SET_HEADER not in original


def test_a_session_keeps_using_the_relay_it_moved_to(servers):
    main = servers(replies={"mail": "452 daily limit"})
    fallback = servers()
    with open_smtp(pair(main, fallback)) as smtp:
        smtp.send_message(message("First"))
        main_connections = main.connections
        smtp.send_message(message("Second"))
    assert main.connections == main_connections
    assert subjects(fallback) == ["Subject: First", "Subject: Second"]


def test_noop_and_quit_reach_the_session(servers):
    main, fallback = servers(), servers()
    smtp = open_smtp(pair(main, fallback))
    assert smtp.noop()[0] == 250
    smtp.quit()


# --- a run of refusals puts the main relay in a cooldown --------------------

def test_three_refusals_in_a_row_skip_the_main_relay_until_the_cooldown_ends(servers, clock):
    main, fallback = servers(replies={"mail": "452 daily limit"}), servers()
    cfg = pair(main, fallback, cooldown=300)
    for number in range(3):
        send(cfg, message(f"Mail {number}"))
    asked_main = main.connections
    send(cfg, message("During the cooldown"))
    assert main.connections == asked_main
    assert len(fallback.messages) == 4

    clock[0] += 301
    send(cfg, message("After the cooldown"))
    assert main.connections == asked_main + 1  # asked again, refused again
    assert len(fallback.messages) == 5


def test_after_the_cooldown_one_refusal_starts_the_next(servers, clock):
    main, fallback = servers(replies={"mail": "452 daily limit"}), servers()
    cfg = pair(main, fallback, cooldown=300)
    for number in range(3):
        send(cfg, message(f"Mail {number}"))
    clock[0] += 301
    send(cfg, message("Probe"))
    asked_main = main.connections
    send(cfg, message("Skipped again"))
    assert main.connections == asked_main


def test_the_main_relay_recovering_ends_the_cooldown_at_once(servers, clock):
    main, fallback = servers(replies={"mail": "452 daily limit"}), servers()
    cfg = pair(main, fallback, cooldown=300)
    for number in range(3):
        send(cfg, message(f"Mail {number}"))
    clock[0] += 301
    main.replies["mail"] = "250 ok"
    send(cfg, message("Back"))
    send(cfg, message("Again"))
    assert subjects(main) == ["Subject: Back", "Subject: Again"]


def test_one_rejected_email_does_not_divert_the_rest(servers, clock):
    main, fallback = servers(), servers()
    cfg = pair(main, fallback)
    main.replies["end"] = "554 spam content"
    send(cfg, message("Rejected"))
    main.replies["end"] = "250 queued"
    send(cfg, message("Fine 1"))
    main.replies["end"] = "554 spam content"
    send(cfg, message("Rejected 2"))
    send(cfg, message("Rejected 3"))
    main.replies["end"] = "250 queued"
    send(cfg, message("Fine 2"))
    assert subjects(main) == ["Subject: Fine 1", "Subject: Fine 2"]  # the success resets the count


def test_a_zero_cooldown_always_asks_the_main_relay_first(servers, clock):
    main, fallback = servers(replies={"mail": "452 daily limit"}), servers()
    cfg = pair(main, fallback, cooldown=0)
    for number in range(5):
        send(cfg, message(f"Mail {number}"))
    assert main.connections == 5 and len(fallback.messages) == 5


def test_during_the_cooldown_a_failing_fallback_hands_the_mail_back_to_the_main_relay(servers, clock):
    main, fallback = servers(replies={"mail": "452 daily limit"}), servers()
    cfg = pair(main, fallback, cooldown=300)
    for number in range(3):
        send(cfg, message(f"Mail {number}"))
    main.replies["mail"] = "250 ok"
    fallback.replies["mail"] = "451 busy"
    send(cfg, message("Rescued"))
    assert subjects(main) == ["Subject: Rescued"]


def test_both_refusing_then_one_recovering_sends_the_next_email(servers, clock):
    main = servers(replies={"mail": "452 daily limit"})
    fallback = servers(replies={"mail": "451 busy"})
    cfg = pair(main, fallback)
    with pytest.raises(smtplib.SMTPSenderRefused):
        send(cfg, message("Lost to both"))
    fallback.replies["mail"] = "250 ok"
    send(cfg, message("Next"))
    assert subjects(fallback) == ["Subject: Next"]


# --- configs ----------------------------------------------------------------

@pytest.fixture
def relays(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_SERVER", "smtp-relay.example.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "main-user")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "main-pass")
    monkeypatch.setattr(settings, "SMTP_FALLBACK_SERVER", "")
    monkeypatch.setattr(settings, "SMTP_FALLBACK_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_FALLBACK_USERNAME", "ses-user")
    monkeypatch.setattr(settings, "SMTP_FALLBACK_PASSWORD", "ses-pass")
    monkeypatch.setattr(settings, "SMTP_FALLBACK_REQUIRE_TLS", True)
    monkeypatch.setattr(settings, "SMTP_FALLBACK_CONFIGURATION_SET", "")
    monkeypatch.setattr(settings, "SMTP_FALLBACK_COOLDOWN_SECONDS", 300)
    return monkeypatch


def test_no_fallback_server_means_the_platform_config_is_unchanged(relays):
    assert "fallback" not in platform_smtp_config("noreply@example.com")


def test_the_platform_config_carries_the_fallback_when_one_is_set(relays):
    relays.setattr(settings, "SMTP_FALLBACK_SERVER", "email-smtp.eu-west-1.amazonaws.com")
    cfg = platform_smtp_config("noreply@example.com")
    assert cfg["host"] == "smtp-relay.example.com"
    assert cfg["fallback"] == {
        "host": "email-smtp.eu-west-1.amazonaws.com", "port": 587, "username": "ses-user",
        "password": "ses-pass", "from_email": "noreply@example.com", "use_ssl": False,
        "require_tls": True, "headers": {},
    }
    assert cfg["fallback_cooldown_seconds"] == 300


def test_the_fallback_sends_as_the_same_address_and_names_its_configuration_set(relays):
    relays.setattr(settings, "SMTP_FALLBACK_SERVER", "email-smtp.eu-west-1.amazonaws.com")
    relays.setattr(settings, "SMTP_FALLBACK_CONFIGURATION_SET", "platform-mail")
    relays.setattr(settings, "SMTP_FALLBACK_PORT", 465)
    cfg = fallback_smtp_config("assistant@example.com")
    assert cfg["from_email"] == "assistant@example.com" and cfg["use_ssl"] is True
    assert cfg["headers"] == {SES_CONFIGURATION_SET_HEADER: "platform-mail"}


def test_the_fallback_can_be_told_a_local_test_relay_has_no_tls(relays):
    relays.setattr(settings, "SMTP_FALLBACK_REQUIRE_TLS", False)
    assert fallback_smtp_config("assistant@example.com")["require_tls"] is False


def test_an_inboxs_own_smtp_never_has_a_fallback(relays):
    relays.setattr(settings, "SMTP_FALLBACK_SERVER", "email-smtp.eu-west-1.amazonaws.com")
    cfg = inbox_smtp_config({"smtp_host": "smtp.acme.com"}, "support@acme.com")
    assert "fallback" not in cfg


def test_the_ticket_sender_uses_the_failover_for_the_platform_account(servers, relays):
    main = servers(replies={"mail": "452 daily limit"})
    fallback = servers()
    relays.setattr(settings, "SMTP_SERVER", "127.0.0.1")
    relays.setattr(settings, "SMTP_PORT", main.port)
    relays.setattr(settings, "SMTP_USERNAME", "")
    relays.setattr(settings, "SMTP_FALLBACK_SERVER", "127.0.0.1")
    relays.setattr(settings, "SMTP_FALLBACK_PORT", fallback.port)
    relays.setattr(settings, "SMTP_FALLBACK_USERNAME", "")
    # The fallback insists on TLS in production; this fake server has none
    relays.setattr(email_channel, "fallback_smtp_config",
                   lambda from_email: fallback.config(from_email=from_email))
    send_smtp(platform_smtp_config("assistant@example.com"), message("Ticket update"))
    assert subjects(fallback) == ["Subject: Ticket update"]
