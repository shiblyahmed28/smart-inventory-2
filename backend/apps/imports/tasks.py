"""Background jobs of the imports app (D-011). Both are safe to run twice: a job that is no longer in the state the
task expects is left alone."""

from __future__ import annotations

from celery import shared_task

from core.common.tasks import BaseTask

from . import services


@shared_task(base=BaseTask, name="imports.validate_job")
def validate_job(job_id: str, actor_id: str | None = None) -> str:
    return str(services.run_validation(job_id, actor_id).status)


@shared_task(base=BaseTask, name="imports.commit_job")
def commit_job(job_id: str, actor_id: str | None = None) -> str:
    return str(services.run_commit(job_id, actor_id).status)
