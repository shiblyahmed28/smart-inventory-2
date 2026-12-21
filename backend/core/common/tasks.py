"""Base class and conventions for background jobs (D-011).

Conventions every task follows:

* **Ids, never instances.** Arguments are JSON values (ids, strings, numbers); the task loads rows itself.
* **Actor.** A task runs either for a user (`actor_id`: the user's id, resolved into that user's effective scope, from
  1.4) or as the system (`actor_id=None`, shown as ``SYSTEM`` in logs and audit). The system principal never has an
  implicit "see everything" scope: a task that touches business data names its organization and scope explicitly.
* **Idempotent.** Running a task twice (retry, duplicate delivery) must give the same result as running it once.
* **Retries.** Transient infrastructure errors retry with exponential backoff and jitter; business errors do not.
* **Logs.** One JSON line at start and one at the end, carrying the task name, task id and actor; the task id is also
  the ``request_id`` of every line the task logs.

Usage::

    @shared_task(base=BaseTask, name="myapp.do_thing")
    def do_thing(thing_id: str, actor_id: str | None = None) -> None: ...
"""

from __future__ import annotations

import logging
import time
from typing import Any

from celery import Task, shared_task
from django.db import InterfaceError, OperationalError

from .context import request_id_var
from .idempotency import purge_expired

logger = logging.getLogger(__name__)

SYSTEM_ACTOR = "SYSTEM"

# Infrastructure hiccups worth retrying; anything else is a bug or a business error and fails loudly.
TRANSIENT_ERRORS = (OperationalError, InterfaceError, ConnectionError, TimeoutError)


def actor_label(actor_id: str | None) -> str:
    """The actor as written in logs: the user id, or ``SYSTEM`` for scheduled and internal jobs."""
    return actor_id or SYSTEM_ACTOR


class BaseTask(Task):
    abstract = True
    autoretry_for = TRANSIENT_ERRORS
    retry_backoff = 2
    retry_backoff_max = 300
    retry_jitter = True
    max_retries = 5
    acks_late = True

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        token = request_id_var.set(self.request.id or "")
        actor = actor_label(kwargs.get("actor_id"))
        started = time.monotonic()
        logger.info("task started", extra={"task": self.name, "task_id": self.request.id, "actor": actor})
        try:
            result = super().__call__(*args, **kwargs)
        except Exception:
            logger.exception("task failed", extra={"task": self.name, "task_id": self.request.id, "actor": actor})
            raise
        else:
            logger.info(
                "task finished",
                extra={
                    "task": self.name,
                    "task_id": self.request.id,
                    "actor": actor,
                    "seconds": round(time.monotonic() - started, 3),
                },
            )
            return result
        finally:
            request_id_var.reset(token)


@shared_task(base=BaseTask, name="common.purge_idempotency_keys")
def purge_idempotency_keys(actor_id: str | None = None) -> int:
    """Delete expired `Idempotency-Key` records (beat: every night, Asia/Dhaka). Safe to run any number of times."""
    deleted = purge_expired()
    logger.info("purged expired idempotency keys", extra={"deleted": deleted, "actor": actor_label(actor_id)})
    return deleted
