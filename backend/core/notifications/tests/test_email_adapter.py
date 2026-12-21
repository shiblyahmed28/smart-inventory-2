"""The SMTP adapter: how failures are reported, and a real message through Mailpit with the administrator copy."""

from __future__ import annotations

import os
import smtplib
import ssl
import urllib.parse
import uuid
from unittest import mock

import pytest

from core.common.tests.test_email_mailpit import api
from core.notifications.adapters.email import EmailDeliveryError, OutgoingEmail, SmtpConfig, SmtpEmailAdapter

CONFIG = SmtpConfig("mail.example.invalid", 587, "TLS", "user", "not-a-real-password", "noreply@example.invalid")
MESSAGE = OutgoingEmail("to@example.invalid", "Subject", "text", "<p>text</p>", bcc="copy@example.invalid")


@pytest.mark.parametrize(
    ("raised", "reason"),
    [
        (smtplib.SMTPAuthenticationError(535, b"no"), "authentication_failed"),
        (smtplib.SMTPRecipientsRefused({}), "recipient_refused"),
        (smtplib.SMTPSenderRefused(550, b"no", "x"), "sender_refused"),
        (smtplib.SMTPDataError(554, b"no"), "smtp_error"),
        (ssl.SSLError("bad certificate"), "tls_failed"),
        (TimeoutError(), "timeout"),
        (ConnectionRefusedError(), "connection_failed"),
    ],
)
def test_failures_become_short_reasons(raised, reason):
    with mock.patch("smtplib.SMTP", side_effect=raised), pytest.raises(EmailDeliveryError) as error:
        SmtpEmailAdapter().send(CONFIG, MESSAGE)
    assert error.value.reason == reason


def test_starttls_login_and_an_envelope_only_bcc():
    with mock.patch("smtplib.SMTP") as factory:
        client = factory.return_value
        client.__enter__.return_value = client
        SmtpEmailAdapter().send(CONFIG, MESSAGE)
    client.starttls.assert_called_once()
    client.login.assert_called_once_with("user", "not-a-real-password")
    sent, kwargs = client.send_message.call_args
    assert kwargs["to_addrs"] == ["to@example.invalid", "copy@example.invalid"]
    assert "copy@example.invalid" not in sent[0].as_string()


def test_ssl_connects_encrypted_from_the_start():
    config = SmtpConfig("mail.example.invalid", 465, "SSL", "", "", "noreply@example.invalid")
    with mock.patch("smtplib.SMTP_SSL") as factory:
        client = factory.return_value
        client.__enter__.return_value = client
        SmtpEmailAdapter().send(config, MESSAGE)
    client.starttls.assert_not_called()
    client.login.assert_not_called()


def test_the_password_is_not_in_the_repr():
    assert "not-a-real-password" not in repr(CONFIG)


@pytest.mark.django_db
def test_the_test_email_reaches_mailpit_with_the_admin_bcc(two_orgs, settings):
    """Integration: needs the compose `mailpit` service, which `make check` starts."""
    settings.ADAPTERS = {**settings.ADAPTERS, "email": "smtp"}
    settings.SMTP_FALLBACK = {
        "host": os.environ.get("EMAIL_HOST", "mailpit"),
        "port": int(os.environ.get("EMAIL_PORT", "1025")),
        "security": "NONE",
        "username": "",
        "password": "",
        "from_email": "noreply@smart-inventory.invalid",
        "admin_bcc": "owner@smart-inventory.invalid",
        "timeout": 10,
    }
    address = f"test-{uuid.uuid4()}@smart-inventory.invalid"
    response = two_orgs.a.client.post("/api/v1/email-config/test/", {"to": address}, format="json")
    assert (response.status_code, response.json()) == (200, {"sent": True, "error": ""})

    query = urllib.parse.quote(f'to:"{address}"')
    found = api("GET", f"/api/v1/search?query={query}")
    assert found["messages_count"] == 1
    message_id = found["messages"][0]["ID"]
    try:
        message = api("GET", f"/api/v1/message/{message_id}")
        assert message["Subject"] == "Smart Inventory: test e-mail"
        assert [entry["Address"] for entry in message["To"]] == [address]
        assert [entry["Address"] for entry in message["Bcc"]] == ["owner@smart-inventory.invalid"]
    finally:
        api("DELETE", "/api/v1/messages", {"IDs": [message_id]})
