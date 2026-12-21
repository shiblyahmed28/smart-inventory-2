from celery import shared_task

from .services import custody, engine, fulfilment


@shared_task(name="workflow.remind_approvers")
def remind_approvers() -> int:
    return engine.remind()


@shared_task(name="workflow.expire_requisitions")
def expire_requisitions() -> int:
    return fulfilment.expire_due()


@shared_task(name="workflow.hold_waiting_requisitions")
def hold_waiting_requisitions() -> int:
    return fulfilment.hold_waiting()


@shared_task(name="workflow.remind_collections")
def remind_collections() -> int:
    return fulfilment.remind_collections()


@shared_task(name="workflow.notify_overdue_custody")
def notify_overdue_custody() -> int:
    return custody.notify_overdue()
