from __future__ import annotations

from celery import shared_task

from core.common.tasks import BaseTask

from .services import reorder, reservations


@shared_task(base=BaseTask, name="inventory.expire_reservations")
def expire_reservations() -> int:
    return reservations.expire_due()


@shared_task(base=BaseTask, name="inventory.announce_expiring")
def announce_expiring() -> int:
    return reorder.announce_expiring()
