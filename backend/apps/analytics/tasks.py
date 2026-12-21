from __future__ import annotations

from celery import shared_task

from core.common.tasks import BaseTask


@shared_task(base=BaseTask, name="analytics.run_report")
def run_report(execution_id: str, actor_id: str | None = None) -> str:
    from .services import reports

    return str(reports.run_queued(execution_id))


@shared_task(base=BaseTask, name="analytics.monthly_snapshots")
def monthly_snapshots(actor_id: str | None = None) -> int:
    from .services import snapshots

    return len(snapshots.run_due())


@shared_task(base=BaseTask, name="analytics.close_abandoned_reports")
def close_abandoned_reports(actor_id: str | None = None) -> int:
    from .services import reports

    return reports.close_abandoned()
