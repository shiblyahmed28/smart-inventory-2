"""Some choices of an organization are fixed once stock has been posted (the valuation method, D-007). This app does
not know the ledger, so the inventory app registers the answer at startup, as `warehouses.stock_presence` does."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from core.common.exceptions import UnprocessableError

from .models import Organization


def _nothing_posted(organization_id: uuid.UUID) -> bool:
    return False


_has_postings: Callable[[uuid.UUID], bool] = _nothing_posted


def register(has_postings: Callable[[uuid.UUID], bool]) -> None:
    global _has_postings
    _has_postings = has_postings


def ensure_no_postings(organization_id: uuid.UUID, field: str) -> None:
    """422 `locked_after_posting` once the organization has stock movements. Locks the organization row first (inside
    the caller's transaction), which waits for a posting in flight: that one holds a share lock on it."""
    Organization.objects.select_for_update(no_key=True).get(pk=organization_id)
    if _has_postings(organization_id):
        message = "This cannot change once stock has been posted."
        raise UnprocessableError(
            message,
            message_bn="মজুত পোস্ট হওয়ার পর এটি বদলানো যায় না।",
            code="locked_after_posting",
            details=[{"field": field, "code": "locked_after_posting", "message": message}],
        )
