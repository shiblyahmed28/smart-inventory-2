"""Rows of the requisition reports (9.4). The analytics app passes the warehouses the caller may see."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping
from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import F, Q, QuerySet
from django.utils import timezone

from core.organizations.models import Organization
from core.rbac import selectors as rbac

from .models import CustodyRecord, CustodyState, EntitlementRule, EntitlementWho, RequisitionLine, RequisitionState
from .services import entitlements

OPEN = (RequisitionState.PENDING_APPROVAL, RequisitionState.APPROVED, RequisitionState.PARTIALLY_ISSUED)
STATE_BN = {
    RequisitionState.PENDING_APPROVAL: "অনুমোদনের অপেক্ষায়",
    RequisitionState.APPROVED: "অনুমোদিত",
    RequisitionState.PARTIALLY_ISSUED: "আংশিক ইস্যু",
    RequisitionState.COMPLETED: "সম্পন্ন",
    RequisitionState.REJECTED: "প্রত্যাখ্যাত",
    RequisitionState.CANCELLED: "বাতিল",
    RequisitionState.EXPIRED: "মেয়াদোত্তীর্ণ",
}


def _lines(organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]) -> Any:
    rows = RequisitionLine.objects.for_org(organization).filter(requisition__warehouse_id__in=warehouse_ids)
    if day := filters.get("date_from"):
        rows = rows.filter(requisition__submitted_at__gte=timezone.make_aware(datetime.combine(day, time.min)))
    if day := filters.get("date_to"):
        end = timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min))
        rows = rows.filter(requisition__submitted_at__lt=end)
    if category := filters.get("category"):
        rows = rows.filter(item__category_id=category)
    if text := filters.get("search"):
        rows = rows.filter(Q(item__code__icontains=text) | Q(item__name_en__icontains=text))
    return rows


class _Rows:
    """A page at a time, finished in Python (status names)."""

    def __init__(self, queryset: QuerySet[Any, dict[str, Any]]) -> None:
        self.queryset = queryset

    @staticmethod
    def _finish(rows: Any) -> list[dict[str, Any]]:
        return [
            {
                **row,
                "status_en": str(RequisitionState(row["state"]).label),
                "status_bn": STATE_BN[RequisitionState(row["state"])],
                "outstanding": max(row["approved"] - row["issued"], Decimal(0)),
            }
            for row in rows
        ]

    def count(self) -> int:
        return self.queryset.count()

    def __getitem__(self, part: slice) -> list[dict[str, Any]]:
        return self._finish(self.queryset[part])

    def __iter__(self) -> Any:
        return iter(self._finish(self.queryset))


def _values(rows: Any) -> _Rows:
    return _Rows(
        rows.values(
            "pk",
            warehouse_id=F("requisition__warehouse_id"),
            warehouse_code=F("requisition__warehouse__code"),
            warehouse_name_en=F("requisition__warehouse__name_en"),
            warehouse_name_bn=F("requisition__warehouse__name_bn"),
            number=F("requisition__number"),
            state=F("requisition__state"),
            submitted_at=F("requisition__submitted_at"),
            requester=F("requisition__requester__display_name"),
            sku=F("item__code"),
            item_name_en=F("item__name_en"),
            item_name_bn=F("item__name_bn"),
            unit_code=F("item__base_uom__code"),
            asked=F("base_qty"),
            approved=F("approved_base_qty"),
            issued=F("issued_base_qty"),
        ).order_by("requisition__warehouse__code", "requisition__number", "line_no", "pk")
    )


def outstanding(organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]) -> Any:
    """What still waits for approval or for the store."""
    return _values(_lines(organization, warehouse_ids, filters).filter(requisition__state__in=OPEN))


def issued_against_asked(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any]
) -> Any:
    """Every submitted line with what became of it."""
    rows = _lines(organization, warehouse_ids, filters).filter(requisition__submitted_at__isnull=False)
    return _values(rows.exclude(requisition__state=RequisitionState.DRAFT))


def entitlement_usage(organization: Organization) -> list[dict[str, Any]]:
    """What each active rule has been drawn on in its current period, per person (or per unit for unit rules)."""
    today = timezone.localdate()
    rules = EntitlementRule.objects.for_org(organization).filter(is_active=True)
    found: list[dict[str, Any]] = []
    for rule in rules.select_related("item", "category", "role", "org_unit", "employee").order_by("id"):
        start = entitlements.period_start(organization, rule.period, today)
        since = timezone.make_aware(datetime.combine(start, time.min))
        lines = RequisitionLine.objects.for_org(organization).filter(last_issued_at__gte=since)
        if rule.item_id:
            lines = lines.filter(item_id=rule.item_id)
        else:
            assert rule.category is not None
            lines = lines.filter(item__category__path__startswith=rule.category.path)
        group = "requisition__requester__display_name"
        if rule.who_type == EntitlementWho.ORG_UNIT:
            assert rule.org_unit_id is not None
            lines = lines.filter(
                requisition__org_unit_id__in=rbac.unit_with_descendants(organization.pk, rule.org_unit_id)
            )
            group = "requisition__organization_id"
        elif rule.who_type == EntitlementWho.EMPLOYEE:
            assert rule.employee_id is not None
            lines = lines.filter(requisition__employee_id=rule.employee_id)
        elif rule.who_type == EntitlementWho.DESIGNATION:
            lines = lines.filter(requisition__employee__designation__iexact=rule.designation.strip())
        else:
            assert rule.role_id is not None
            lines = lines.filter(requisition__requester_id__in=rbac.user_ids_with_role(organization, rule.role_id))
        drawn: dict[Any, Decimal] = defaultdict(Decimal)
        for line, qty in entitlements.drawn_since(organization, lines, since, group):
            drawn[line[group]] += qty
        target = rule.role or rule.org_unit or rule.employee
        who = target.name_en if target else rule.designation
        what = f"{rule.item.code} {rule.item.name_en}" if rule.item else str(rule.category.name_en)  # type: ignore[union-attr]
        for person, used in sorted(drawn.items(), key=lambda x: str(x[0])):
            found.append(
                {
                    "rule": who,
                    "person": "" if rule.who_type == EntitlementWho.ORG_UNIT else person,
                    "what": what,
                    "period": rule.period,
                    "since": start,
                    "allowed": rule.qty,
                    "used": used,
                    "remaining": rule.qty - used,
                }
            )
    return found


def custody(
    organization: Organization, warehouse_ids: Collection[uuid.UUID], filters: Mapping[str, Any], *, overdue: bool
) -> list[dict[str, Any]]:
    """What is out with people, issued from these warehouses; `overdue` keeps what is past its date."""
    today = timezone.localdate()
    rows = CustodyRecord.objects.for_org(organization).filter(warehouse_id__in=warehouse_ids, state=CustodyState.OPEN)
    if overdue:
        rows = rows.filter(due_date__lt=today)
    if category := filters.get("category"):
        rows = rows.filter(item__category_id=category)
    if text := filters.get("search"):
        rows = rows.filter(Q(item__code__icontains=text) | Q(item__name_en__icontains=text))
    rows = rows.select_related(
        "warehouse", "item__base_uom", "unit", "issued_txn", "party__user", "party__employee", "party__org_unit"
    ).order_by("warehouse__code", "due_date", "id")
    return [
        {
            "warehouse_id": x.warehouse_id,
            "warehouse_code": x.warehouse.code,
            "warehouse_name_en": x.warehouse.name_en,
            "warehouse_name_bn": x.warehouse.name_bn,
            "holder_en": x.party.display_name_en,
            "holder_bn": x.party.display_name_bn,
            "sku": x.item.code,
            "item_name_en": x.item.name_en,
            "item_name_bn": x.item.name_bn,
            "oid": x.unit.oid if x.unit else "",
            "unit_code": x.item.base_uom.code,
            "outstanding": x.outstanding,
            "number": x.issued_txn.number,
            "received_at": x.received_at,
            "due_date": x.due_date,
            "days_over": max((today - x.due_date).days, 0) if x.due_date else 0,
        }
        for x in rows
    ]
