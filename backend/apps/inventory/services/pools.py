"""The pool and grade masters, and which pools an item may be held in (CR-101). Retired, never deleted."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from django.db import IntegrityError, transaction

from apps.masterdata.models import Item
from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import ConflictError, NotFoundError, ValidationFailed
from core.organizations.models import Organization

from ..models import ItemPool, StockGrade, StockPool

POOL_FIELDS = ("code", "name_en", "name_bn", "sort", "color")
GRADE_FIELDS = ("code", "name_en", "name_bn", "sort", "value_factor")


def _fields(model: type[StockPool] | type[StockGrade]) -> tuple[str, ...]:
    return POOL_FIELDS if model is StockPool else GRADE_FIELDS


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def _summary(row: StockPool | StockGrade) -> dict[str, str]:
    return {name: str(getattr(row, name)) for name in (*_fields(type(row)), "is_active")}


def _save(row: StockPool | StockGrade) -> None:
    row.code = row.code.strip().upper()
    if not row.code:
        raise _invalid("code", "A code is required.", "কোড আবশ্যক।", "required")
    try:
        with transaction.atomic():
            row.save()
    except IntegrityError as error:
        if "_org_code_uniq" not in str(error):
            raise
        raise ConflictError(
            "This code is already used.", message_bn="কোডটি আগেই ব্যবহৃত।", code="duplicate_code"
        ) from None


@transaction.atomic
def create[M: (StockPool, StockGrade)](
    model: type[M], actor: User, organization: Organization, data: dict[str, Any]
) -> M:
    row = model(
        organization=organization,
        created_by=actor,
        updated_by=actor,
        **{name: data[name] for name in _fields(model) if name in data},
    )
    _save(row)
    audit.record(actor, f"inventory.{model.__name__.lower()}.created", row, {"after": _summary(row)})
    return row


@transaction.atomic
def update[M: (StockPool, StockGrade)](
    model: type[M], actor: User, organization: Organization, pk: uuid.UUID, data: dict[str, Any]
) -> M:
    """Change the fields given; `is_active` retires or restores it. The default stays in use."""
    row = model.objects.for_org(organization).select_for_update().filter(pk=pk).first()
    if row is None:
        raise NotFoundError()
    before = _summary(row)
    for name in _fields(model):
        if name in data:
            setattr(row, name, data[name])
    active = data.get("is_active")
    if active is False and row.is_default:
        raise _invalid("is_active", "The default stays in use.", "ডিফল্টটি নিষ্ক্রিয় করা যায় না।", "default")
    row.updated_by = actor
    _save(row)
    if active is False and row.is_active:
        row.deactivate(actor)
    elif active is True and not row.is_active:
        row.reactivate()
    audit.record(actor, f"inventory.{model.__name__.lower()}.updated", row, audit.diff(before, _summary(row)))
    return row


@transaction.atomic
def set_item_pools(
    actor: User, organization: Organization, item_id: uuid.UUID, pool_ids: Sequence[uuid.UUID]
) -> list[uuid.UUID]:
    """Replace the item's pool list. Empty: it may be held in every pool. Stock already held stays where it is."""
    item = Item.objects.filter(organization=organization, pk=item_id).select_for_update().first()
    if item is None:
        raise NotFoundError()
    wanted = list(dict.fromkeys(pool_ids))
    if StockPool.objects.for_org(organization).filter(pk__in=wanted, is_active=True).count() != len(wanted):
        raise NotFoundError()
    rows = ItemPool.objects.for_org(organization).filter(item=item)
    before = sorted(str(x) for x in rows.values_list("pool_id", flat=True))
    rows.delete()
    ItemPool.objects.bulk_create(
        ItemPool(organization=organization, item=item, pool_id=pk, created_by=actor, updated_by=actor) for pk in wanted
    )
    changes = audit.diff({"pools": before}, {"pools": sorted(str(x) for x in wanted)})
    audit.record(actor, "inventory.item_pools.updated", item, changes)
    return wanted
