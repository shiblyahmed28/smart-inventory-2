"""The statuses and adjustment reasons every organization starts with. Idempotent: found by code, never overwritten,
so an organization's own wording (or a deactivated reason) survives a second run."""

from __future__ import annotations

import uuid

from core.common.exceptions import NotFoundError
from core.organizations.models import Organization

from ..models import AdjustmentReason, InventoryStatus, ReasonDirection, StatusCode, StockGrade, StockPool, StockState

# code, name_en, name_bn, counts_as_stock, available_for_issue, stock_state
SYSTEM_STATUSES: tuple[tuple[str, str, str, bool, bool, str], ...] = (
    (StatusCode.AVAILABLE, "Available", "প্রাপ্তিসাধ্য", True, True, StockState.UNRESTRICTED),
    (StatusCode.IN_TRANSIT, "In transit", "পরিবহনে", True, False, StockState.IN_TRANSFER),
    (StatusCode.DAMAGED, "Damaged", "ক্ষতিগ্রস্ত", True, False, StockState.BLOCKED),
    (StatusCode.QUARANTINED, "Quarantined", "কোয়ারেন্টাইনে", True, False, StockState.BLOCKED),
    (StatusCode.LOST, "Lost", "হারানো", False, False, ""),
    (StatusCode.EXPIRED, "Expired", "মেয়াদোত্তীর্ণ", True, False, StockState.BLOCKED),
    (StatusCode.RETURNED, "Returned", "ফেরত", True, False, StockState.RETURNS),
    (StatusCode.DISPOSED, "Disposed", "নিষ্পত্তিকৃত", False, False, ""),
    (StatusCode.SCRAP_PENDING, "Scrap pending", "বাতিলের অপেক্ষায়", True, False, StockState.BLOCKED),
    (StatusCode.QUALITY_INSPECTION, "Quality inspection", "মান পরিদর্শন", True, False, StockState.QUALITY_INSPECTION),
)  # fmt: skip

# code, name_en, name_bn, direction
SYSTEM_REASONS: tuple[tuple[str, str, str, str], ...] = (
    ("COUNT_CORRECTION", "Count correction", "গণনা সংশোধন", ReasonDirection.EITHER),
    ("FOUND", "Found stock", "পাওয়া মজুত", ReasonDirection.INCREASE),
    ("DAMAGE", "Damaged", "ক্ষতিগ্রস্ত", ReasonDirection.DECREASE),
    ("THEFT", "Theft or loss", "চুরি বা হারানো", ReasonDirection.DECREASE),
    ("LOST", "Lost in custody", "হেফাজতে হারানো", ReasonDirection.DECREASE),
    ("EXPIRY", "Expired", "মেয়াদোত্তীর্ণ", ReasonDirection.DECREASE),
    ("DATA_ENTRY_ERROR", "Data entry error", "তথ্য প্রবেশে ভুল", ReasonDirection.EITHER),
    ("OTHER", "Other (explain in remarks)", "অন্যান্য (মন্তব্যে ব্যাখ্যা করুন)", ReasonDirection.EITHER),
)  # fmt: skip


def ensure_default_statuses(organization: Organization) -> int:
    """Create the system statuses the organization lacks. Returns how many were created."""
    have = set(InventoryStatus.objects.for_org(organization).values_list("code", flat=True))
    rows = [
        InventoryStatus(
            organization=organization,
            code=code,
            name_en=name_en,
            name_bn=name_bn,
            counts_as_stock=counts,
            available_for_issue=available,
            is_system=True,
            stock_state=state,
        )
        for code, name_en, name_bn, counts, available, state in SYSTEM_STATUSES
        if code not in have
    ]
    InventoryStatus.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


def ensure_default_reasons(organization: Organization) -> int:
    have = set(AdjustmentReason.objects.for_org(organization).values_list("code", flat=True))
    rows = [
        AdjustmentReason(
            organization=organization, code=code, name_en=name_en, name_bn=name_bn, direction=direction, is_system=True
        )
        for code, name_en, name_bn, direction in SYSTEM_REASONS
        if code not in have
    ]
    AdjustmentReason.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


DEFAULT_POOL = ("GENERAL", "General", "সাধারণ")
DEFAULT_GRADE = ("STANDARD", "Standard", "সাধারণ মান")


def ensure_default_dimensions(organization: Organization) -> int:
    """The default pool and grade (CR-101): what a stock line gets when nothing names one."""
    made = 0
    wanted: tuple[tuple[type[StockPool] | type[StockGrade], tuple[str, str, str]], ...] = (
        (StockPool, DEFAULT_POOL),
        (StockGrade, DEFAULT_GRADE),
    )
    for model, (code, name_en, name_bn) in wanted:
        if not model.objects.for_org(organization).filter(is_default=True).exists():
            model.objects.bulk_create(
                [model(organization=organization, code=code, name_en=name_en, name_bn=name_bn, is_default=True)],  # type: ignore[list-item]
                ignore_conflicts=True,
            )
            made += 1
    return made


def default_dimension_ids(organization: Organization) -> tuple[uuid.UUID, uuid.UUID]:
    """(default pool, default grade), made if the organization has none yet."""
    for _ in range(2):
        pool = StockPool.objects.for_org(organization).filter(is_default=True).values_list("pk", flat=True).first()
        grade = StockGrade.objects.for_org(organization).filter(is_default=True).values_list("pk", flat=True).first()
        if pool is not None and grade is not None:
            return pool, grade
        ensure_default_dimensions(organization)
    raise NotFoundError()


def ensure_defaults(organization: Organization) -> int:
    """Returns how many statuses and reasons were created; the default pool and grade are made too, uncounted."""
    ensure_default_dimensions(organization)
    return ensure_default_statuses(organization) + ensure_default_reasons(organization)
