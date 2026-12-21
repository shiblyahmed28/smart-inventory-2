"""Scheduled jobs of the audit app."""

from __future__ import annotations

import logging

from celery import shared_task

from core.common.tasks import BaseTask, actor_label

logger = logging.getLogger(__name__)


@shared_task(base=BaseTask, name="audit.sync_login_events")
def sync_login_events(actor_id: str | None = None) -> int:
    """Copy new Keycloak user events into the login history (beat: every 5 minutes). Safe to run any number of times."""
    from .services.login_events import sync

    added = sync()
    logger.info("login events synced", extra={"added": added, "actor": actor_label(actor_id)})
    return added
