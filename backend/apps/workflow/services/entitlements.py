"""Entitlement rules (9.3): who may draw how much of what per period, and what a requisition that asks for more meets.

Consumption is what was **issued** (less returns), counted from the start of the current period. A rule for an
organization unit is one shared quota of the unit and those below it; the other kinds give each matching person their
own."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.masterdata import selectors as masterdata
from core.accounts import selectors as accounts
from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import NotFoundError, PermissionDeniedError
from core.organizations import selectors as org_selectors
from core.organizations import services as org_services
from core.organizations.models import Organization
from core.rbac import selectors as rbac

from ..models import (
    EntitlementMode,
    EntitlementPeriod,
    EntitlementRule,
    EntitlementWho,
    Requisition,
    RequisitionIssue,
    RequisitionLine,
)
from .design import invalid

MANAGE = "workflow.entitlement.manage"
WHO_FIELD = {
    EntitlementWho.ROLE: "role",
    EntitlementWho.DESIGNATION: "designation",
    EntitlementWho.ORG_UNIT: "org_unit",
    EntitlementWho.EMPLOYEE: "employee",
}


# ---------------------------------------------------------------- evaluation
@dataclass(frozen=True)
class Hit:
    """One rule that applies to a line, and whether the requisition as a whole goes over it."""

    rule: uuid.UUID
    mode: str
    period: str
    allowed: Decimal
    used: Decimal
    asked: Decimal
    extra_role: uuid.UUID | None

    @property
    def over(self) -> bool:
        return self.used + self.asked > self.allowed

    def stored(self) -> dict[str, Any]:
        return {
            "rule": str(self.rule), "mode": self.mode, "period": self.period, "allowed": str(self.allowed),
            "used": str(self.used), "asked": str(self.asked), "over": self.over,
            "extra_role": str(self.extra_role) if self.extra_role else None,
        }  # fmt: skip


def period_start(organization: Organization, period: str, day: date) -> date:
    """The first day of the period holding `day`; years and quarters follow the fiscal year."""
    if period == EntitlementPeriod.DAY:
        return day
    if period == EntitlementPeriod.MONTH:
        return day.replace(day=1)
    year = org_selectors.fiscal_years(organization).filter(start_date__lte=day, end_date__gte=day).first()
    start = (year or org_services.get_or_create_fiscal_year(None, organization, day)).start_date
    if period == EntitlementPeriod.YEAR:
        return start
    months = (day.year - start.year) * 12 + day.month - start.month
    month = start.month - 1 + months // 3 * 3
    return date(start.year + month // 12, month % 12 + 1, 1)


def _applies_to(organization: Organization, rule: EntitlementRule, requisition: Requisition) -> Q | None:
    """None when the rule is not about this request; else which earlier lines count against it."""
    if rule.who_type == EntitlementWho.ORG_UNIT:
        assert rule.org_unit_id is not None
        units = rbac.unit_with_descendants(organization.pk, rule.org_unit_id)
        return Q(requisition__org_unit_id__in=units) if requisition.org_unit_id in units else None
    mine = Q(requisition__requester_id=requisition.requester_id)
    if rule.who_type == EntitlementWho.ROLE:
        assert rule.role_id is not None
        holders = set(rbac.user_ids_with_role(organization, rule.role_id))
        return mine if requisition.requester_id in holders else None
    if rule.who_type == EntitlementWho.EMPLOYEE:
        return mine if requisition.employee_id == rule.employee_id else None
    if requisition.employee_id is None:
        return None
    employee = accounts.employees_of(organization).filter(pk=requisition.employee_id).first()
    designation = employee.designation.strip().casefold() if employee else ""
    return mine if designation and designation == rule.designation.strip().casefold() else None


def _covers(rule: EntitlementRule, line: RequisitionLine) -> bool:
    if rule.item_id:
        return line.item_id == rule.item_id
    assert rule.category is not None
    return line.item.category.path.startswith(rule.category.path)


def evaluate(organization: Organization, requisition: Requisition, lines: Sequence[RequisitionLine]) -> list[list[Hit]]:
    """For each line the rules that apply to it. `lines` need `item__category`."""
    found: list[list[Hit]] = [[] for _ in lines]
    today = timezone.localdate()
    rules = EntitlementRule.objects.for_org(organization).filter(is_active=True).select_related("category")
    for rule in rules.order_by("id"):
        indexes = [i for i, line in enumerate(lines) if _covers(rule, line)]
        if not indexes:
            continue
        theirs = _applies_to(organization, rule, requisition)
        if theirs is None:
            continue
        since = timezone.make_aware(datetime.combine(period_start(organization, rule.period, today), time.min))
        what = (
            Q(item_id=rule.item_id)
            if rule.item_id
            else Q(item__category__path__startswith=rule.category.path if rule.category else "")
        )
        lines_drawn = RequisitionLine.objects.for_org(organization).filter(theirs, what, last_issued_at__gte=since)
        drawn = sum((qty for _, qty in drawn_since(organization, lines_drawn, since)), Decimal(0))
        hit = Hit(
            rule=rule.pk, mode=rule.mode, period=rule.period, allowed=rule.qty, used=drawn,
            asked=sum((lines[i].base_qty for i in indexes), Decimal(0)), extra_role=rule.extra_role_id,
        )  # fmt: skip
        for i in indexes:
            found[i].append(hit)
    return found


def drawn_since(organization: Organization, lines: Any, since: datetime, *fields: str) -> list[tuple[Any, Decimal]]:
    """What each line has drawn inside the period: issued less returned, less what left the store before `since`.
    `lines` are those issued since then; each row carries `id`, `requisition_id` and `fields`."""
    rows = list(lines.values("id", "requisition_id", "issued_base_qty", "returned_base_qty", *fields))
    earlier: dict[str, Decimal] = defaultdict(Decimal)
    before = RequisitionIssue.objects.for_org(organization).filter(
        requisition_id__in={x["requisition_id"] for x in rows},
        reversed_at__isnull=True,
        transaction__posted_at__lt=since,
    )
    for picks in before.values_list("picks", flat=True):
        for pick in picks:
            earlier[pick["line"]] += Decimal(pick["qty"])
    return [(x, max(x["issued_base_qty"] - x["returned_base_qty"] - earlier[str(x["id"])], Decimal(0))) for x in rows]


# ---------------------------------------------------------------- design
def ensure_may_manage(actor: User, organization: Organization) -> None:
    if not rbac.effective_scope(actor, organization, MANAGE).everything:
        raise PermissionDeniedError(
            "Entitlements are set for the whole organization.",
            message_bn="প্রাপ্যতার নিয়ম পুরো প্রতিষ্ঠানের জন্য নির্ধারিত হয়।",
        )


def _mine(rows: Any, pk: uuid.UUID) -> Any:
    found = rows.filter(pk=pk).first()
    if found is None:
        raise NotFoundError()
    return found


def _apply(organization: Organization, rule: EntitlementRule, data: Mapping[str, Any]) -> None:
    """`data` holds ids for role, org_unit, employee, item, category and extra_role."""
    for name in ("who_type", "designation", "qty", "period", "mode"):
        if name in data:
            setattr(rule, name, data[name])
    finders = {
        "role": rbac.roles(organization),
        "extra_role": rbac.roles(organization),
        "org_unit": org_selectors.org_units(organization),
        "employee": accounts.employees_of(organization),
        "item": masterdata.items(organization),
        "category": masterdata.categories(organization),
    }
    for name, rows in finders.items():
        if name in data:
            setattr(rule, name, _mine(rows, data[name]) if data[name] else None)
    wanted = WHO_FIELD[EntitlementWho(rule.who_type)]
    for name in WHO_FIELD.values():
        if name != wanted:
            setattr(rule, name, "" if name == "designation" else None)
    if not (rule.designation.strip() if wanted == "designation" else getattr(rule, f"{wanted}_id")):
        raise invalid(wanted, "Say who the rule is for.", "নিয়মটি কার জন্য তা দিন।", "required")
    if bool(rule.item_id) == bool(rule.category_id):
        raise invalid("item", "Choose an item or a category, one of the two.", "পণ্য অথবা শ্রেণির একটি বেছে নিন।")
    if rule.qty < 0:
        raise invalid("qty", "The quantity cannot be negative.", "পরিমাণ ঋণাত্মক হতে পারে না।")
    if rule.mode != EntitlementMode.EXTRA_APPROVAL:
        rule.extra_role = None
    elif rule.extra_role_id is None:
        raise invalid(
            "extra_role", "Say who gives the extra approval.", "অতিরিক্ত অনুমোদন কে দেবেন তা দিন।", "required"
        )


def _summary(rule: EntitlementRule) -> dict[str, Any]:
    return {
        "who": [rule.who_type, str(rule.role_id or rule.org_unit_id or rule.employee_id or rule.designation)],
        "what": str(rule.item_id or rule.category_id),
        "qty": str(rule.qty),
        "period": rule.period,
        "mode": rule.mode,
        "is_active": rule.is_active,
    }


def _record(actor: User, action: str, rule: EntitlementRule, before: Mapping[str, Any]) -> None:
    after = _summary(rule)
    changes = {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}
    audit.record(actor, f"workflow.entitlement.{action}", rule, changes)


def _locked(organization: Organization, pk: uuid.UUID) -> EntitlementRule:
    rule = EntitlementRule.objects.for_org(organization).select_for_update().filter(pk=pk).first()
    if rule is None:
        raise NotFoundError()
    return rule


@transaction.atomic
def create_rule(actor: User, organization: Organization, data: Mapping[str, Any]) -> EntitlementRule:
    ensure_may_manage(actor, organization)
    rule = EntitlementRule(organization=organization, created_by=actor, updated_by=actor)
    _apply(organization, rule, data)
    rule.save()
    _record(actor, "created", rule, {})
    return rule


@transaction.atomic
def update_rule(actor: User, organization: Organization, pk: uuid.UUID, data: Mapping[str, Any]) -> EntitlementRule:
    ensure_may_manage(actor, organization)
    rule = _locked(organization, pk)
    before = _summary(rule)
    _apply(organization, rule, data)
    rule.updated_by = actor
    rule.save()
    _record(actor, "updated", rule, before)
    return rule


@transaction.atomic
def set_active(actor: User, organization: Organization, pk: uuid.UUID, active: bool) -> EntitlementRule:
    ensure_may_manage(actor, organization)
    rule = _locked(organization, pk)
    before = _summary(rule)
    if active:
        rule.reactivate()
    else:
        rule.deactivate(actor)
    _record(actor, "reactivated" if active else "deactivated", rule, before)
    return rule
