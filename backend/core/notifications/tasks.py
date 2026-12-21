"""Background jobs of the notification engine."""

from __future__ import annotations

import uuid
from typing import Any

from celery import Task, shared_task

from core.common.tasks import BaseTask

from . import services


@shared_task(base=BaseTask, name="notifications.dispatch_event")
def dispatch_event(code: str, event_id: str, payload: dict[str, Any], actor_id: str | None = None) -> int:
    queued = services.fan_out(code, uuid.UUID(event_id), payload)
    for delivery_id in queued:
        deliver_email.delay(str(delivery_id))
    return len(queued)


@shared_task(base=BaseTask, bind=True, name="notifications.deliver_email", max_retries=services.MAX_ATTEMPTS - 1)
def deliver_email(self: Task[Any, Any], delivery_id: str, actor_id: str | None = None) -> None:
    if services.attempt_delivery(uuid.UUID(delivery_id)):
        raise self.retry(countdown=30 * 2**self.request.retries)
