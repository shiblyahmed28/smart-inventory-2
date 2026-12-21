"""Reads of the imports app. Every query starts from the organization (invariant 11)."""

from __future__ import annotations

from django.db.models import QuerySet

from core.accounts.models import User
from core.organizations.models import Organization
from core.rbac import selectors as rbac_selectors

from .entities import ENTITIES
from .models import ImportJob, ImportJobRow


def jobs(organization: Organization, actor: User | None = None) -> QuerySet[ImportJob]:
    """The jobs of the organization. With `actor`, only the kinds of data the person may view organization-wide:
    a job's rows hold the uploaded data, so they are as private as the screen for that data."""
    found = ImportJob.objects.for_org(organization).select_related("created_by")
    if actor is None:
        return found
    allowed = [
        key
        for key, entity in ENTITIES.items()
        if rbac_selectors.effective_scope(actor, organization, entity.export_permission).everything
    ]
    return found.filter(entity__in=allowed)


def rows(job: ImportJob, outcome: str | None = None) -> QuerySet[ImportJobRow]:
    found = ImportJobRow.objects.filter(job=job)
    return found.filter(outcome=outcome) if outcome else found
