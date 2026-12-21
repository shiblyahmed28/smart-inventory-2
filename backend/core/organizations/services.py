"""Writes for organizations (the only place that changes these tables)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction

from core.accounts.models import User
from core.audit import services as audit
from core.common import events
from core.common.colors import MIN_BRAND_CONTRAST, contrast_ratio, normalize_hex
from core.common.exceptions import ConflictError, PermissionDeniedError, ValidationFailed
from core.rbac import selectors as rbac_selectors

from . import ledger_lock, selectors
from .models import CostCentre, FiscalYear, Organization, OrganizationMembership, OrgUnit

MAX_TREE_DEPTH = 12


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def _assign(instance: Any, data: dict[str, Any], fields: tuple[str, ...]) -> None:
    for name in fields:
        if name in data:
            setattr(instance, name, data[name])


def _audit_created(actor: User | None, action: str, obj: Any, fields: tuple[str, ...], **where: Any) -> None:
    audit.record(actor, f"organizations.{action}", obj, audit.diff({}, audit.snapshot(obj, fields)), **where)


def _audit_changed(actor: User | None, action: str, obj: Any, before: dict[str, Any], **where: Any) -> None:
    audit.record(actor, f"organizations.{action}", obj, audit.diff(before, audit.snapshot(obj, tuple(before))), **where)


def _unit_of(user: User) -> uuid.UUID | None:
    profile = getattr(user, "profile", None)
    return profile.org_unit_id if profile else None


# ---------------------------------------------------------------- organizations
ORG_FIELDS = (
    "name_en",
    "name_bn",
    "legal_name",
    "logo_path",
    "brand_color",
    "default_language",
    "timezone",
    "fiscal_year_start_month",
    "base_currency",
    "valuation_method",
    "industry_profile",
)


def _validate_organization(data: dict[str, Any]) -> None:
    colour = data.get("brand_color")
    if colour:
        normal = normalize_hex(colour)
        if normal is None:
            raise _invalid("brand_color", "Use a hex colour like #1F4E79.", "#1F4E79 এর মতো হেক্স রঙ দিন।")
        ratio = contrast_ratio(normal)
        if ratio < MIN_BRAND_CONTRAST:
            raise _invalid(
                "brand_color",
                f"This colour is too light (contrast {ratio:.1f}:1 on white, at least {MIN_BRAND_CONTRAST}:1 needed).",
                f"রঙটি খুব হালকা (সাদার উপর কনট্রাস্ট {ratio:.1f}:1, কমপক্ষে {MIN_BRAND_CONTRAST}:1 দরকার)।",
                "low_contrast",
            )
        data["brand_color"] = normal
    if "timezone" in data:
        try:
            ZoneInfo(data["timezone"])
        except (ZoneInfoNotFoundError, ValueError):
            raise _invalid("timezone", "Unknown time zone.", "অজানা টাইম জোন।") from None


@transaction.atomic
def create_organization(actor: User | None, data: dict[str, Any]) -> Organization:
    data = dict(data)
    _validate_organization(data)
    code = data["code"].strip().upper()
    if Organization.objects.filter(code=code).exists():
        raise _invalid(
            "code", "This organization code is already used.", "এই প্রতিষ্ঠান কোডটি ইতিমধ্যে ব্যবহৃত।", "duplicate"
        )
    organization = Organization(code=code, created_by=actor, updated_by=actor)
    _assign(organization, data, ORG_FIELDS)
    organization.save()
    _audit_created(actor, "organization.created", organization, ("code", *ORG_FIELDS), organization=organization)
    _event("organization.created", actor, organization.pk)
    return organization


@transaction.atomic
def update_organization(actor: User, organization: Organization, data: dict[str, Any]) -> Organization:
    data = dict(data)
    _validate_organization(data)
    before = audit.snapshot(organization, ORG_FIELDS)
    wanted = data.get("valuation_method")
    if wanted is not None and wanted != organization.valuation_method:
        ledger_lock.ensure_no_postings(organization.pk, "valuation_method")
    _assign(organization, data, ORG_FIELDS)
    organization.updated_by = actor
    organization.save()
    _audit_changed(actor, "organization.updated", organization, before, organization=organization)
    _event("organization.updated", actor, organization.pk)
    return organization


@transaction.atomic
def set_organization_active(actor: User, organization: Organization, active: bool) -> Organization:
    before = audit.snapshot(organization, ("is_active",))
    organization.updated_by = actor
    organization.deactivate(actor) if not active else organization.reactivate()
    action = "organization.activated" if active else "organization.deactivated"
    _audit_changed(actor, action, organization, before, organization=organization)
    _event("organization.activated" if active else "organization.deactivated", actor, organization.pk)
    return organization


def _rbac_changed(organization_id: uuid.UUID) -> None:
    """Membership decides whether assignments count, so cached scopes are dropped (now, and after commit)."""
    rbac_selectors.bump_rbac_version(organization_id)
    transaction.on_commit(lambda: rbac_selectors.bump_rbac_version(organization_id))


def _event(name: str, actor: User | None, organization_id: uuid.UUID, **payload: Any) -> None:
    """Tell the rest of the system. The audit entry is not a subscriber: it is written in the same transaction."""
    events.publish(
        f"organizations.{name}", actor_id=getattr(actor, "pk", None), organization_id=organization_id, **payload
    )


# ---------------------------------------------------------------- org units
def _unit_tree_changed(unit: OrgUnit) -> None:
    """RBAC scopes of kind ORG_UNIT depend on the tree: tell it (core.rbac drops its cached scopes)."""
    events.publish("organizations.org_unit.changed", organization_id=unit.organization_id, unit_id=unit.pk)


UNIT_FIELDS = ("name_en", "name_bn", "type")


def _unit_parent(organization: Organization, parent_id: uuid.UUID | None) -> OrgUnit | None:
    if parent_id is None:
        return None
    parent = selectors.org_units(organization).filter(pk=parent_id).first()  # another organization's unit: not found
    if parent is None:
        raise _invalid("parent", "Parent unit not found.", "মূল ইউনিট পাওয়া যায়নি।", "not_found")
    return parent


def _head_user(organization: Organization, head_user_id: uuid.UUID | None) -> User | None:
    if head_user_id is None:
        return None
    user = (  # the head is a member of this organization (users are global; another organization's user is not found)
        User.objects.filter(
            pk=head_user_id,
            is_active=True,
            memberships__organization=organization,
            memberships__is_active=True,
        )
        .distinct()
        .first()
    )
    if user is None:
        raise _invalid("head_user", "User not found.", "ব্যবহারকারী পাওয়া যায়নি।", "not_found")
    return user


@transaction.atomic
def create_org_unit(actor: User | None, organization: Organization, data: dict[str, Any]) -> OrgUnit:
    code = data["code"].strip().upper()
    if selectors.org_units(organization).filter(code=code).exists():
        raise _invalid("code", "This unit code is already used.", "এই ইউনিট কোডটি ইতিমধ্যে ব্যবহৃত।", "duplicate")
    unit = OrgUnit(organization=organization, code=code, created_by=actor, updated_by=actor)
    _assign(unit, data, UNIT_FIELDS)
    unit.parent = _unit_parent(organization, data.get("parent"))
    unit.head_user = _head_user(organization, data.get("head_user"))
    unit.save()
    _audit_created(actor, "org_unit.created", unit, ("code", "parent", "head_user", *UNIT_FIELDS), org_unit_id=unit.pk)
    _unit_tree_changed(unit)
    return unit


@transaction.atomic
def update_org_unit(actor: User, unit: OrgUnit, data: dict[str, Any]) -> OrgUnit:
    """Name, type and head. The parent changes only through `move_org_unit` (cycle-safe)."""
    before = audit.snapshot(unit, ("head_user", *UNIT_FIELDS))
    _assign(unit, data, UNIT_FIELDS)
    if "head_user" in data:
        unit.head_user = _head_user(unit.organization, data["head_user"])
    unit.updated_by = actor
    unit.save()
    _audit_changed(actor, "org_unit.updated", unit, before, org_unit_id=unit.pk)
    _event("org_unit.updated", actor, unit.organization_id, unit_id=unit.pk)
    return unit


@transaction.atomic
def move_org_unit(actor: User, unit: OrgUnit, new_parent_id: uuid.UUID | None) -> OrgUnit:
    """Re-parent a unit. A unit can never become its own ancestor (400)."""
    parent = _unit_parent(unit.organization, new_parent_id)
    depth = 0
    cursor = parent
    while cursor is not None:
        if cursor.pk == unit.pk:
            raise _invalid(
                "parent",
                "A unit cannot be moved under itself or one of its own sub-units.",
                "ইউনিটকে নিজের বা নিজের অধীন ইউনিটের নিচে সরানো যাবে না।",
                "cycle",
            )
        depth += 1
        if depth > MAX_TREE_DEPTH:
            raise _invalid("parent", "The unit tree would be too deep.", "ইউনিট ট্রি অতিরিক্ত গভীর হবে।", "too_deep")
        cursor = cursor.parent
    before = audit.snapshot(unit, ("parent",))
    unit.parent = parent
    unit.updated_by = actor
    unit.save()
    _audit_changed(actor, "org_unit.moved", unit, before, org_unit_id=unit.pk)
    _unit_tree_changed(unit)
    return unit


@transaction.atomic
def set_org_unit_active(actor: User, unit: OrgUnit, active: bool) -> OrgUnit:
    if not active and unit.children.filter(is_active=True).exists():
        raise ConflictError(
            "Deactivate or move the sub-units first.", message_bn="আগে অধীন ইউনিটগুলো নিষ্ক্রিয় বা সরিয়ে নিন।"
        )
    before = audit.snapshot(unit, ("is_active",))
    unit.updated_by = actor
    unit.deactivate(actor) if not active else unit.reactivate()
    _audit_changed(actor, "org_unit.activated" if active else "org_unit.deactivated", unit, before, org_unit_id=unit.pk)
    _unit_tree_changed(unit)
    return unit


# ---------------------------------------------------------------- cost centres
@transaction.atomic
def create_cost_centre(actor: User, organization: Organization, data: dict[str, Any]) -> CostCentre:
    code = data["code"].strip().upper()
    if selectors.cost_centres(organization).filter(code=code).exists():
        raise _invalid(
            "code", "This cost centre code is already used.", "এই কস্ট সেন্টার কোডটি ইতিমধ্যে ব্যবহৃত।", "duplicate"
        )
    centre = CostCentre(organization=organization, code=code, created_by=actor, updated_by=actor)
    _assign(centre, data, ("name_en", "name_bn"))
    centre.org_unit = _unit_parent_for_centre(organization, data.get("org_unit"))
    centre.save()
    fields = ("code", "name_en", "name_bn", "org_unit")
    _audit_created(actor, "cost_centre.created", centre, fields, org_unit_id=centre.org_unit_id)
    _event("cost_centre.created", actor, organization.pk, cost_centre_id=centre.pk)
    return centre


def _unit_parent_for_centre(organization: Organization, unit_id: uuid.UUID | None) -> OrgUnit | None:
    if unit_id is None:
        return None
    unit = selectors.org_units(organization).filter(pk=unit_id).first()
    if unit is None:
        raise _invalid("org_unit", "Unit not found.", "ইউনিট পাওয়া যায়নি।", "not_found")
    return unit


@transaction.atomic
def update_cost_centre(actor: User, centre: CostCentre, data: dict[str, Any]) -> CostCentre:
    before = audit.snapshot(centre, ("name_en", "name_bn", "org_unit"))
    _assign(centre, data, ("name_en", "name_bn"))
    if "org_unit" in data:
        centre.org_unit = _unit_parent_for_centre(centre.organization, data["org_unit"])
    centre.updated_by = actor
    centre.save()
    _audit_changed(actor, "cost_centre.updated", centre, before, org_unit_id=centre.org_unit_id)
    _event("cost_centre.updated", actor, centre.organization_id, cost_centre_id=centre.pk)
    return centre


@transaction.atomic
def set_cost_centre_active(actor: User, centre: CostCentre, active: bool) -> CostCentre:
    before = audit.snapshot(centre, ("is_active",))
    centre.updated_by = actor
    centre.deactivate(actor) if not active else centre.reactivate()
    action = "cost_centre.activated" if active else "cost_centre.deactivated"
    _audit_changed(actor, action, centre, before, org_unit_id=centre.org_unit_id)
    _event("cost_centre.activated" if active else "cost_centre.deactivated", actor, centre.organization_id,
           cost_centre_id=centre.pk)  # fmt: skip
    return centre


# ---------------------------------------------------------------- fiscal years
@dataclass(frozen=True)
class FiscalYearSpan:
    code: str
    start_date: date
    end_date: date


def fiscal_year_for(day: date, organization: Organization) -> FiscalYearSpan:
    """The fiscal year containing `day`, from the organization's start month (default 7: July-June).

    2026-06-30 -> 2025-26, 2026-07-01 -> 2026-27. A January start gives calendar years ("2026").
    """
    month = organization.fiscal_year_start_month
    start_year = day.year if day.month >= month else day.year - 1
    start = date(start_year, month, 1)
    end = date(start_year + 1, month, 1) - timedelta(days=1)
    code = str(start_year) if month == 1 else f"{start_year}-{(start_year + 1) % 100:02d}"
    return FiscalYearSpan(code=code, start_date=start, end_date=end)


@transaction.atomic
def get_or_create_fiscal_year(actor: User | None, organization: Organization, day: date) -> FiscalYear:
    span = fiscal_year_for(day, organization)
    year, created = FiscalYear.objects.get_or_create(
        organization=organization,
        code=span.code,
        defaults={"start_date": span.start_date, "end_date": span.end_date, "created_by": actor, "updated_by": actor},
    )
    if created:
        _audit_created(actor, "fiscal_year.created", year, ("code", "start_date", "end_date", "is_closed"))
    return year


@transaction.atomic
def create_fiscal_year(actor: User, organization: Organization, data: dict[str, Any]) -> FiscalYear:
    start, end = data["start_date"], data["end_date"]
    if start >= end:
        raise _invalid(
            "end_date", "The end date must be after the start date.", "শেষ তারিখ শুরুর পরে হতে হবে।", "range"
        )
    if selectors.fiscal_years(organization).filter(start_date__lte=end, end_date__gte=start).exists():
        raise ConflictError(
            "This period overlaps an existing fiscal year.", message_bn="এই সময়কাল বিদ্যমান অর্থবছরের সঙ্গে মিলে যায়।"
        )
    if selectors.fiscal_years(organization).filter(code=data["code"]).exists():
        raise _invalid(
            "code", "This fiscal year code is already used.", "এই অর্থবছর কোডটি ইতিমধ্যে ব্যবহৃত।", "duplicate"
        )
    year = FiscalYear.objects.create(
        organization=organization,
        code=data["code"],
        start_date=start,
        end_date=end,
        is_closed=data.get("is_closed", False),
        created_by=actor,
        updated_by=actor,
    )
    _audit_created(actor, "fiscal_year.created", year, ("code", "start_date", "end_date", "is_closed"))
    _event("fiscal_year.created", actor, organization.pk, fiscal_year_id=year.pk)
    return year


# ---------------------------------------------------------------- memberships
@transaction.atomic
def add_membership(
    actor: User | None, organization: Organization, user_id: uuid.UUID, is_default: bool | None
) -> OrganizationMembership:
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        raise _invalid("user", "User not found.", "ব্যবহারকারী পাওয়া যায়নি।", "not_found")
    membership = OrganizationMembership.objects.filter(user=user, organization=organization).first()
    if membership is not None and membership.is_active:
        raise ConflictError("The user is already a member.", message_bn="ব্যবহারকারী ইতিমধ্যে সদস্য।")
    if actor is not None and not actor.is_super_admin and selectors.has_membership_elsewhere(user, organization):
        raise PermissionDeniedError(
            "This person already belongs to another organization: only a super admin can add them here.",
            message_bn="এই ব্যক্তি অন্য প্রতিষ্ঠানের সদস্য: শুধু সুপার অ্যাডমিন যুক্ত করতে পারেন।",
            code="shared_user",
        )
    if membership is None:
        membership = OrganizationMembership(user=user, organization=organization, created_by=actor)
    membership.is_active = True
    membership.updated_by = actor
    membership.save()
    has_default = OrganizationMembership.objects.filter(user=user, is_default=True, is_active=True).exists()
    _audit_created(actor, "membership.created", membership, ("user", "is_active"), org_unit_id=_unit_of(user))
    if is_default or (is_default is None and not has_default):
        _make_default(actor, membership)
    _rbac_changed(organization.pk)
    _event("membership.created", actor, organization.pk, membership_id=membership.pk, user_id=user.pk)
    return membership


@transaction.atomic
def set_default_membership(actor: User | None, membership: OrganizationMembership) -> OrganizationMembership:
    """Choose the user's default organization. For a person in several organizations only a super admin may."""
    if (
        actor is not None
        and not actor.is_super_admin
        and selectors.has_membership_elsewhere(membership.user, membership.organization)
    ):
        raise PermissionDeniedError(
            "This person also belongs to another organization: only a super admin can change them.",
            message_bn="এই ব্যক্তি অন্য প্রতিষ্ঠানেরও সদস্য: শুধু সুপার অ্যাডমিন পরিবর্তন করতে পারেন।",
            code="shared_user",
        )
    return _make_default(actor, membership)


def _make_default(actor: User | None, membership: OrganizationMembership) -> OrganizationMembership:
    """Make this the user's one default membership (the others are cleared first: partial unique index)."""
    if not membership.is_active:
        raise _invalid(
            "is_default", "An inactive membership cannot be the default.", "নিষ্ক্রিয় সদস্যপদ ডিফল্ট হতে পারে না।"
        )
    OrganizationMembership.objects.filter(user=membership.user, is_default=True).exclude(pk=membership.pk).update(
        is_default=False
    )
    was_default = membership.is_default
    membership.is_default = True
    membership.updated_by = actor
    membership.save()
    if not was_default:
        before = {"is_default": False}
        unit_id = _unit_of(membership.user)
        _audit_changed(
            actor, "membership.default_changed", membership, before,
            organization=membership.organization_id, org_unit_id=unit_id,
        )  # fmt: skip
    _event("membership.default_changed", actor, membership.organization_id, user_id=membership.user_id)
    return membership


def _guard_membership_change(actor: User, membership: OrganizationMembership) -> None:
    """Switching a person off (or on) in an organization is managing that person: same rules as the user itself."""
    if actor.is_super_admin:
        return
    if actor.pk == membership.user_id:
        raise PermissionDeniedError(
            "You cannot change your own membership.",
            message_bn="নিজের সদস্যপদ পরিবর্তন করা যাবে না।",
            code="self_membership",
        )
    if selectors.has_membership_elsewhere(membership.user, membership.organization):
        raise PermissionDeniedError(
            "This person also belongs to another organization: only a super admin can change them.",
            message_bn="এই ব্যক্তি অন্য প্রতিষ্ঠানেরও সদস্য: শুধু সুপার অ্যাডমিন পরিবর্তন করতে পারেন।",
            code="shared_user",
        )
    from core.rbac import services as rbac_services

    rbac_services.guard_manage_user(actor, membership.organization, membership.user)


@transaction.atomic
def deactivate_membership(actor: User, membership: OrganizationMembership) -> OrganizationMembership:
    _guard_membership_change(actor, membership)
    before = audit.snapshot(membership, ("is_active", "is_default"))
    membership.is_active = False
    membership.is_default = False
    membership.updated_by = actor
    membership.save()
    _audit_changed(actor, "membership.deactivated", membership, before, org_unit_id=_unit_of(membership.user))
    replacement = (
        OrganizationMembership.objects.filter(user=membership.user, is_active=True, organization__is_active=True)
        .order_by("joined_at")
        .first()
    )
    if replacement is not None:  # the user keeps a default so the header still resolves
        _make_default(actor, replacement)
    _rbac_changed(membership.organization_id)
    _event("membership.deactivated", actor, membership.organization_id, user_id=membership.user_id)
    return membership


@transaction.atomic
def reactivate_membership(actor: User, membership: OrganizationMembership) -> OrganizationMembership:
    _guard_membership_change(actor, membership)
    before = audit.snapshot(membership, ("is_active",))
    membership.is_active = True
    membership.updated_by = actor
    membership.save()
    _audit_changed(actor, "membership.reactivated", membership, before, org_unit_id=_unit_of(membership.user))
    if not OrganizationMembership.objects.filter(user=membership.user, is_default=True, is_active=True).exists():
        _make_default(actor, membership)
    _rbac_changed(membership.organization_id)
    _event("membership.reactivated", actor, membership.organization_id, user_id=membership.user_id)
    return membership
