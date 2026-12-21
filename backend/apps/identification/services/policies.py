"""Identification policies (CONCEPT §2, §35): item > item type > warehouse > organization; nothing said means
OPTIONAL. REQUIRED is enforced on what a person enters, by the posting service (D-071).

The check proves that the line came with a code that names it, not that a device read it: no server can know that."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from django.db import transaction

from apps.inventory import selectors as inventory_selectors
from apps.inventory.services.posting import PostingLine, PostingRequest, register_line_check
from apps.masterdata import selectors as masterdata_selectors
from apps.warehouses import selectors as warehouse_selectors
from core.accounts.models import User
from core.audit import services as audit
from core.common.exceptions import NotFoundError, UnprocessableError
from core.organizations.models import Organization

from ..models import IdentificationPolicy, PolicyLevel, PolicyValue, Technology
from .scanning import clean

AUDITED = ("technology", "level", "target_id", "value")
SCANNED = ("SCAN", "CAMERA")


def _check_target(organization: Organization, level: str, target_id: uuid.UUID | None) -> None:
    if level == PolicyLevel.ORGANIZATION:
        return
    rows: Any = {
        PolicyLevel.WAREHOUSE: warehouse_selectors.warehouses(organization),
        PolicyLevel.ITEM_TYPE: masterdata_selectors.item_types(organization),
        PolicyLevel.ITEM: masterdata_selectors.items(organization),
    }[PolicyLevel(level)]
    if not rows.filter(pk=target_id).exists():
        raise NotFoundError()


@transaction.atomic
def set_policy(
    actor: User,
    organization: Organization,
    technology: str,
    level: str,
    target_id: uuid.UUID | None,
    value: str,
) -> IdentificationPolicy:
    """Say, or change, what one level says about one technology."""
    if level == PolicyLevel.ORGANIZATION:
        target_id = None
    _check_target(organization, level, target_id)
    row, made = IdentificationPolicy.objects.select_for_update().get_or_create(
        organization=organization,
        technology=technology,
        level=level,
        target_id=target_id,
        defaults={"value": value, "created_by": actor, "updated_by": actor},
    )
    before = {} if made else audit.snapshot(row, AUDITED)
    if not made and row.value != value:
        row.value, row.updated_by = value, actor
        row.save()
    after = audit.snapshot(row, AUDITED)
    if before != after:
        audit.record(actor, "identification.policy.set", row, audit.diff(before, after))
    return row


@transaction.atomic
def remove(actor: User, policy: IdentificationPolicy) -> None:
    """The level says nothing again, so the next one up decides."""
    audit.record(
        actor, "identification.policy.removed", policy, audit.diff(audit.snapshot(policy, AUDITED), {})
    )  # fmt: skip
    policy.delete()


def target_labels(organization: Organization) -> dict[uuid.UUID, str]:
    """What the warehouses, item types and items named by policies are called (their codes)."""
    wanted = {x for x in IdentificationPolicy.objects.for_org(organization).values_list("target_id", flat=True) if x}
    found: dict[uuid.UUID, str] = {}
    for rows in (
        warehouse_selectors.warehouses(organization),
        masterdata_selectors.item_types(organization),
        masterdata_selectors.items(organization),
    ):
        found.update(rows.filter(pk__in=wanted).values_list("pk", "code"))
    return found


class Resolver:
    """The policies of one organization, read once for a whole posting."""

    def __init__(self, organization: Organization) -> None:
        self.said = {
            (x.technology, x.level, x.target_id): x.value for x in IdentificationPolicy.objects.for_org(organization)
        }

    def value(self, technology: str, *, warehouse_id: uuid.UUID, item_type_id: uuid.UUID, item_id: uuid.UUID) -> str:
        for level, target in (
            (PolicyLevel.ITEM, item_id),
            (PolicyLevel.ITEM_TYPE, item_type_id),
            (PolicyLevel.WAREHOUSE, warehouse_id),
            (PolicyLevel.ORGANIZATION, None),
        ):
            found = self.said.get((technology, level, target))
            if found:
                return str(found)
        return str(PolicyValue.OPTIONAL)


def _proven(
    organization: Organization, line: PostingLine, required: Sequence[str], item_code: str, serial: str
) -> bool:
    """Does every required technology have a code among those given that names this line: the unit where there is
    one, else the item or its lot?"""
    entered = line.identification
    assert entered is not None
    if entered.method not in SCANNED:
        return False
    targets: set[tuple[str, uuid.UUID | None]] = (
        {("UNIT", line.unit_id)} if line.unit_id else {("ITEM", line.item_id), ("LOT", line.lot_id)}
    )
    named: set[str] = set()
    for raw in entered.values:
        value, kind = clean(organization, raw)
        technology = Technology.QR if kind else Technology.BARCODE
        if technology not in required or technology in named:
            continue
        # a device's own serial number is the barcode on its body (D-071)
        if technology == Technology.BARCODE and serial and value == serial:
            named.add(technology)
            continue
        if not line.unit_id and value == item_code and kind in ("", "ITEM"):
            named.add(technology)
            continue
        # a radio tag's identifier says nothing about a barcode or QR having been read
        rows = inventory_selectors.identifiers(organization).filter(
            value=value, is_active=True, technology__in=Technology.values
        )
        if any((x.target_type, x.target_id) in targets for x in rows):
            named.add(technology)
    return named >= set(required)


def check_lines(request: PostingRequest) -> None:
    """422 `identification_required`, one detail per line that needs a scan and has none."""
    entered = [(n, x) for n, x in enumerate(request.lines) if x.identification is not None]
    if not entered:
        return
    resolver = Resolver(request.organization)
    if PolicyValue.REQUIRED not in resolver.said.values():
        return
    items = {
        x.pk: x for x in masterdata_selectors.items(request.organization).filter(pk__in={x.item_id for _, x in entered})
    }
    serials = dict(
        inventory_selectors.units(request.organization)
        .filter(pk__in={x.unit_id for _, x in entered if x.unit_id})
        .values_list("pk", "serial_no")
    )
    details: list[dict[str, object]] = []
    for number, line in entered:
        item = items[line.item_id]
        required = [
            technology
            for technology in Technology.values
            if resolver.value(
                technology, warehouse_id=request.warehouse_id, item_type_id=item.item_type_id, item_id=item.pk
            )
            == PolicyValue.REQUIRED
        ]
        serial = serials.get(line.unit_id, "") if line.unit_id else line.serial_no
        if required and not _proven(request.organization, line, required, item.code, serial):
            details.append(
                {
                    "field": f"lines[{number}]",
                    "code": "identification_required",
                    "message": f"{item.code} has to be scanned here.",
                }
            )
    if details:
        raise UnprocessableError(
            "Scan the items that have to be scanned, then post again.",
            message_bn="যে পণ্য স্ক্যান করা বাধ্যতামূলক সেগুলো স্ক্যান করে আবার পোস্ট করুন।",
            code="identification_required",
            details=details,
        )


def register() -> None:
    register_line_check(check_lines)
