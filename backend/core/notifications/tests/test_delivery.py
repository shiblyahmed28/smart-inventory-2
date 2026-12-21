"""Sending queued e-mails: success, retry with backoff, and giving up."""

from __future__ import annotations

import uuid

import pytest

from core.notifications import services, tasks
from core.notifications.adapters.email import MockEmailAdapter
from core.notifications.models import NotificationDelivery

pytestmark = pytest.mark.django_db


@pytest.fixture
def delivery(two_orgs):
    return NotificationDelivery.objects.create(
        organization=two_orgs.a.organization,
        event_type="rbac.assignment.created",
        event_id=uuid.uuid4(),
        channel="EMAIL",
        recipient="abul@example.invalid",
        subject="Role granted",
        body_text="You have a new role.",
        body_html="You have a new role.",
    )


def test_a_queued_delivery_is_sent_once(delivery, outbox):
    assert services.attempt_delivery(delivery.pk) is False
    assert services.attempt_delivery(delivery.pk) is False
    delivery.refresh_from_db()
    assert (delivery.status, delivery.attempts, len(outbox)) == ("SENT", 1, 1)
    assert delivery.sent_at and delivery.provider_message_id


def test_a_failed_delivery_is_retried_then_logged_as_failed(delivery, outbox):
    MockEmailAdapter.failures = ["connection_failed"] * 10
    tasks.deliver_email.apply(args=[str(delivery.pk)])
    delivery.refresh_from_db()
    assert delivery.status == "FAILED"
    assert delivery.attempts == services.MAX_ATTEMPTS
    assert delivery.error == "connection_failed"
    assert len(MockEmailAdapter.failures) == 10 - services.MAX_ATTEMPTS
    assert outbox == []


def test_a_passing_failure_is_retried_and_then_sent(delivery, outbox):
    MockEmailAdapter.failures = ["timeout", "timeout"]
    tasks.deliver_email.apply(args=[str(delivery.pk)])
    delivery.refresh_from_db()
    assert (delivery.status, delivery.attempts, delivery.error) == ("SENT", 3, "")


def test_system_notifications_carry_the_admin_copy(delivery, outbox, settings):
    settings.SMTP_FALLBACK = {**settings.SMTP_FALLBACK, "admin_bcc": "owner@example.invalid"}
    services.attempt_delivery(delivery.pk)
    assert outbox[0].message.bcc == "owner@example.invalid"


def test_other_events_do_not(delivery, outbox, settings):
    settings.SMTP_FALLBACK = {**settings.SMTP_FALLBACK, "admin_bcc": "owner@example.invalid"}
    NotificationDelivery.objects.update(event_type="testing.not.a.system.event")
    services.attempt_delivery(delivery.pk)
    assert outbox[0].message.bcc == ""


def test_a_send_that_breaks_unexpectedly_is_also_given_up(delivery, outbox):
    MockEmailAdapter.send = broken  # type: ignore[method-assign]
    try:
        for _ in range(services.MAX_ATTEMPTS):
            services.attempt_delivery(delivery.pk)
    finally:
        MockEmailAdapter.send = SEND  # type: ignore[method-assign]
    delivery.refresh_from_db()
    assert (delivery.status, delivery.attempts, delivery.error) == ("FAILED", services.MAX_ATTEMPTS, "unexpected")


SEND = MockEmailAdapter.send


def broken(*args: object, **kwargs: object) -> str:
    raise RuntimeError("the library broke")
