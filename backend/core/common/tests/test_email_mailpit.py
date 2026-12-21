"""Integration test: a mail sent through Django's SMTP backend arrives in Mailpit and is read back through its API.

Needs the compose `mailpit` service (`make test` / `make check` start it). Address: MAILPIT_API_URL (SMTP: EMAIL_HOST).
"""

import json
import os
import urllib.parse
import urllib.request
import uuid

from django.core import mail
from django.test import override_settings

API = os.environ.get("MAILPIT_API_URL", "http://mailpit:8025").rstrip("/")


def api(method: str, path: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        f"{API}{path}", data=data, method=method, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        raw = response.read()
        try:
            return json.loads(raw)
        except ValueError:  # Mailpit answers some calls with plain text ("ok")
            return None


def test_default_email_settings_come_from_the_environment(settings):
    # base.py reads EMAIL_* from the environment (compose points them at Mailpit); SMTP is the default backend.
    assert os.environ.get("EMAIL_HOST", "localhost") == settings.EMAIL_HOST
    assert int(os.environ.get("EMAIL_PORT", "25")) == settings.EMAIL_PORT
    assert settings.DEFAULT_FROM_EMAIL


def test_sent_mail_is_visible_in_mailpit(settings):
    subject = f"Smart Inventory smoke test {uuid.uuid4()}"
    with override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST=os.environ.get("EMAIL_HOST", "mailpit"),
        EMAIL_PORT=int(os.environ.get("EMAIL_PORT", "1025")),
    ):
        sent = mail.send_mail(
            subject, "Hello from the smoke test.", "Smart Inventory <noreply@localhost>", ["store@demo.invalid"]
        )
    assert sent == 1
    query = urllib.parse.quote(f'subject:"{subject}"')
    try:
        found = api("GET", f"/api/v1/search?query={query}")
        assert found["messages_count"] == 1
        message = api("GET", f"/api/v1/message/{found['messages'][0]['ID']}")
        assert message["Subject"] == subject
        assert message["To"][0]["Address"] == "store@demo.invalid"
        assert "Hello from the smoke test." in message["Text"]
    finally:  # leave the developer's inbox as it was
        ids = [m["ID"] for m in api("GET", f"/api/v1/search?query={query}")["messages"]]
        if ids:
            api("DELETE", "/api/v1/messages", {"IDs": ids})
