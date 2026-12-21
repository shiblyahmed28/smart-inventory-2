"""Reads of the identification app."""

from __future__ import annotations

import uuid

from django.db.models import QuerySet
from django.utils import timezone

from core.accounts.models import User
from core.organizations.models import Organization

from .models import IdentificationPolicy, LabelPrintJob, LabelTemplate, ScanLine, ScanSession, SessionState


def templates(organization: Organization) -> QuerySet[LabelTemplate]:
    return LabelTemplate.objects.for_org(organization).order_by("code")


def print_jobs(organization: Organization, printed_by: uuid.UUID | None = None) -> QuerySet[LabelPrintJob]:
    """The whole history, or one person's."""
    rows = LabelPrintJob.objects.for_org(organization).select_related("template", "created_by").order_by("-id")
    return rows if printed_by is None else rows.filter(created_by_id=printed_by)


def sessions_of(organization: Organization, actor: User, direction: str) -> QuerySet[ScanSession]:
    """The caller's own sessions: a session is nobody else's."""
    return (
        ScanSession.objects.for_org(organization)
        .filter(created_by=actor, direction=direction)
        .select_related("warehouse", "supplier", "counterparty")
        .order_by("-created_at")
    )


def without_expired(rows: QuerySet[ScanSession]) -> QuerySet[ScanSession]:
    """The list leaves out what can no longer be used; its own address still answers, so it can be discarded."""
    return rows.exclude(state=SessionState.OPEN, expires_at__lte=timezone.now())


def session_lines(session: ScanSession) -> list[ScanLine]:
    return list(session.lines.select_related("item", "unit", "location").order_by("row_no"))


def policies(organization: Organization) -> QuerySet[IdentificationPolicy]:
    return IdentificationPolicy.objects.for_org(organization).order_by("technology", "level", "id")
