"""Mass stock in and out (CONCEPT §45, §48; D-072): scans are collected in a session kept on the server, then posted
as one ordinary stock document, so numbering, policies, events and reversal are those of the document.

A session belongs to who started it and needs the mass permission and the document's own permission in its
warehouse. It expires `identification.scan_session_hours` after it was started."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.inventory import selectors as inventory_selectors
from apps.inventory.services.documents import drafts, stock_in, stock_out
from apps.masterdata import selectors as masterdata_selectors
from apps.warehouses import selectors as warehouse_selectors
from core.accounts.models import User
from core.common.exceptions import (
    InvalidState,
    NotFoundError,
    PermissionDeniedError,
    UnprocessableError,
    ValidationFailed,
)
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope
from core.settings_registry import selectors as settings_selectors
from core.settings_registry import services as settings_services

from ..models import Direction, ScanLine, ScanResult, ScanSession, SessionState
from .scanning import clean, resolve

MAX_ROWS = drafts.MAX_LINES
SERIES = "identification.scansession"
PERMISSIONS = {
    Direction.IN: ("inventory.mass_stock_in.post", stock_in.KIND),
    Direction.OUT: ("inventory.mass_stock_out.post", stock_out.KIND),
}


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def check_scope(actor: User, organization: Organization, direction: str, warehouse_id: uuid.UUID) -> None:
    """403 without both permissions; a warehouse outside either scope, or of another organization, is 404."""
    permission, kind = PERMISSIONS[Direction(direction)]
    for code in (permission, kind.permission):
        scope = effective_scope(actor, organization, code)
        if not scope.granted:
            raise PermissionDeniedError()
        if not warehouse_selectors.warehouses_in_scope(organization, scope).filter(pk=warehouse_id).exists():
            raise NotFoundError()


def _party(organization: Organization, header: dict[str, Any]) -> None:
    for name, rows in (
        ("supplier_id", masterdata_selectors.suppliers(organization)),
        ("counterparty_id", masterdata_selectors.parties(organization)),
    ):
        if header.get(name) and not rows.filter(pk=header[name], is_active=True).exists():
            raise NotFoundError()


@transaction.atomic
def start(
    actor: User, organization: Organization, direction: str, warehouse_id: uuid.UUID, header: dict[str, Any]
) -> ScanSession:
    check_scope(actor, organization, direction, warehouse_id)
    _party(organization, header)
    hours = int(settings_selectors.get("identification.scan_session_hours", org=organization))
    number = settings_services.next_number(
        organization,
        SERIES,
        timezone.localdate(timezone.now()),
        default_prefix="SCN",
        warehouse_id=warehouse_id,
    )
    return ScanSession.objects.create(
        organization=organization,
        number=number,
        direction=direction,
        warehouse_id=warehouse_id,
        expires_at=timezone.now() + timedelta(hours=hours),
        created_by=actor,
        updated_by=actor,
        **header,
    )


def _locked(
    actor: User, organization: Organization, direction: str, pk: uuid.UUID, *, expired_too: bool = False
) -> ScanSession:
    """The caller's open session, row-locked: 404 when it is not theirs, 409 when posted, discarded or expired."""
    session = (
        ScanSession.objects.for_org(organization)
        .select_for_update()
        .filter(pk=pk, direction=direction, created_by=actor)
        .first()
    )
    if session is None:
        raise NotFoundError()
    check_scope(actor, organization, direction, session.warehouse_id)
    _require_open(session, expired_too)
    return session


def _require_open(session: ScanSession, expired_too: bool = False) -> None:
    if session.state != SessionState.OPEN:
        raise InvalidState()
    if not expired_too and session.expires_at <= timezone.now():
        raise InvalidState("This scan session has expired. Start a new one.", code="session_expired")


@transaction.atomic
def update(
    actor: User, organization: Organization, direction: str, pk: uuid.UUID, header: dict[str, Any]
) -> ScanSession:
    session = _locked(actor, organization, direction, pk)
    _party(organization, header)
    for name, value in header.items():
        setattr(session, name, value)
    session.updated_by = actor
    session.save()
    return session


@transaction.atomic
def discard(actor: User, organization: Organization, direction: str, pk: uuid.UUID) -> None:
    session = _locked(actor, organization, direction, pk, expired_too=True)
    session.state, session.updated_by = SessionState.DISCARDED, actor
    session.save()


def _next_row(session: ScanSession, adding: int) -> int:
    if session.lines.count() + adding > MAX_ROWS:
        raise _invalid("lines", f"A session holds at most {MAX_ROWS} rows.", "সেশনে সারি অনেক বেশি।", "too_many")
    return int(session.lines.aggregate(top=Max("row_no"))["top"] or 0) + 1


# --- mass stock out ----------------------------------------------------------------------------------------------


def _find_unit(actor: User, organization: Organization, raw: str) -> tuple[Any, str]:
    """The unit a code or serial number names, among those the caller may see; else (None, why)."""
    try:
        found = resolve(actor, organization, raw)
    except NotFoundError:
        found = None
    units = inventory_selectors.units(organization)
    if found is not None:
        if found.unit_id is None:
            return None, "not_a_unit"
        return units.get(pk=found.unit_id), ""
    value, _ = clean(organization, raw)
    view = effective_scope(actor, organization, "inventory.stock.view")
    rows = list(inventory_selectors.units_with_serial(organization, value)[:20]) if value else []
    seen = [x for x in rows if view.everything or x.current_warehouse_id in view.warehouse_ids]
    if len(seen) == 1:
        return seen[0], ""
    return None, "serial_on_several" if seen else "unknown"


def _judge_out(session: ScanSession, unit: Any, reserved: set[uuid.UUID]) -> tuple[str, str, str]:
    """(result, reason, note) of one unit, as things stand now."""
    if unit.current_location_id is None:
        return ScanResult.ALREADY_ISSUED, "", inventory_selectors.last_transaction_number(unit)
    if unit.current_warehouse_id != session.warehouse_id:
        return ScanResult.OUT_OF_SCOPE, "other_warehouse", ""
    if not unit.status.available_for_issue:
        return ScanResult.OUT_OF_SCOPE, "not_issuable", ""
    if unit.pk in reserved:
        return ScanResult.OUT_OF_SCOPE, "reserved", ""
    return ScanResult.VALID, "", ""


@transaction.atomic
def scan_out(actor: User, organization: Organization, pk: uuid.UUID, value: str, method: str) -> tuple[ScanLine, bool]:
    """Add one scan; (row, True) when it is on the list already, which changes nothing."""
    session = _locked(actor, organization, Direction.OUT, pk)
    value = value.strip()
    unit, why = _find_unit(actor, organization, value)
    earlier = session.lines.filter(unit=unit) if unit is not None else session.lines.filter(value=value)
    existing = earlier.first()
    if existing is not None:
        return existing, True
    result, reason, note = (
        _judge_out(session, unit, inventory_selectors.reserved_units(organization, [unit.pk]))
        if unit is not None
        else (ScanResult.NOT_FOUND, why, "")
    )
    row = ScanLine.objects.create(
        organization=organization,
        session=session,
        row_no=_next_row(session, 1),
        value=value,
        method=method,
        scanned_values=[value],
        result=result,
        reason=reason,
        note=note,
        unit=unit,
        item_id=unit.item_id if unit else None,
        location_id=unit.current_location_id if unit else None,
        qty=Decimal(1) if unit else None,
        created_by=actor,
        updated_by=actor,
    )
    return row, False


# --- mass stock in -----------------------------------------------------------------------------------------------


def effective(row: ScanLine, first: ScanLine) -> dict[str, Any]:
    """What a row will receive: its own values, else the first row's. Lot and cost are of an item, so they are only
    taken over by rows of the first row's item."""
    item_id = row.item_id or first.item_id
    same = item_id == first.item_id
    return {
        "item_id": item_id,
        "location_id": row.location_id or first.location_id,
        "lot_no": row.lot_no or (first.lot_no if same else ""),
        "unit_cost": row.unit_cost if row.unit_cost is not None else (first.unit_cost if same else None),
    }


def _check_row(session: ScanSession, organization: Organization, fields: dict[str, Any]) -> None:
    if (
        fields.get("item_id")
        and not masterdata_selectors.items(organization).filter(pk=fields["item_id"], is_active=True).exists()
    ):
        raise NotFoundError()
    if (
        fields.get("location_id")
        and not warehouse_selectors.locations(organization)
        .filter(pk=fields["location_id"], warehouse_id=session.warehouse_id)
        .exists()
    ):
        raise NotFoundError()


def _tracking(organization: Organization, item_id: uuid.UUID) -> str:
    return str(masterdata_selectors.items(organization).get(pk=item_id).tracking_mode)


@transaction.atomic
def add_rows(
    actor: User,
    organization: Organization,
    pk: uuid.UUID,
    *,
    value: str = "",
    method: str = "MANUAL",
    fields: dict[str, Any] | None = None,
    count: int = 1,
) -> tuple[ScanLine, bool]:
    """Add what was scanned or typed. A code of an item makes a row of that item; any other code is the serial number
    of a serialized item (the row's or the first row's). `count` > 1 makes that many rows, for units whose serial
    numbers or OIDs are to be generated."""
    session = _locked(actor, organization, Direction.IN, pk)
    fields = {k: v for k, v in (fields or {}).items() if v not in (None, "")}
    value = value.strip()
    first = session.lines.filter(result=ScanResult.VALID).first()
    result, reason = ScanResult.VALID, ""
    if value:
        try:
            found = resolve(actor, organization, value)
        except NotFoundError:
            found = None
        if found is not None and found.target_type == "ITEM":
            fields["item_id"] = found.item_id
        elif found is not None and found.target_type == "UNIT":
            result, reason = ScanResult.OUT_OF_SCOPE, "unit_exists"
        elif found is not None:
            result, reason = ScanResult.NOT_FOUND, "not_an_item"
        else:
            item_id = fields.get("item_id") or (first.item_id if first else None)
            if item_id and _tracking(organization, item_id) == "SERIALIZED":
                fields["serial_no"] = clean(organization, value)[0][:100]
            else:
                result, reason = ScanResult.NOT_FOUND, "unknown"
    _check_row(session, organization, fields)
    item_id = fields.get("item_id") or (first.item_id if first else None)
    if result == ScanResult.VALID and item_id is None:
        raise _invalid("item", "Choose the item on the first row.", "প্রথম সারিতে পণ্য বেছে নিন।", "required")
    serial = fields.get("serial_no", "")
    if serial and any(
        x.serial_no == serial and (x.item_id or (first and first.item_id)) == item_id
        for x in session.lines.filter(serial_no=serial)
    ):
        return session.lines.filter(serial_no=serial).first(), True  # type: ignore[return-value]
    if result == ScanResult.VALID and serial:
        count = 1
    if result == ScanResult.VALID and _tracking(organization, item_id) == "SERIALIZED":  # type: ignore[arg-type]
        fields["qty"] = Decimal(1)
    elif result == ScanResult.VALID:
        fields.setdefault("qty", Decimal(1))
    top = _next_row(session, count)
    scanned = [value] if value else []
    rows = ScanLine.objects.bulk_create(
        ScanLine(
            organization=organization,
            session=session,
            row_no=top + offset,
            value=value,
            method=method,
            scanned_values=scanned,
            result=result,
            reason=reason,
            created_by=actor,
            updated_by=actor,
            **fields,
        )
        for offset in range(count)
    )
    return rows[0], False


def _check_still_postable(session: ScanSession, organization: Organization, row: ScanLine) -> None:
    """A change that would only be refused when posting is refused now, while the person is looking at the row."""
    first = session.lines.filter(result=ScanResult.VALID).first()
    if first is None:
        return
    first = row if first.pk == row.pk else first
    item_id = effective(row, first)["item_id"]
    if item_id is None:
        raise _invalid("item", "Choose the item on the first row.", "প্রথম সারিতে পণ্য বেছে নিন।", "required")
    if _tracking(organization, item_id) != "SERIALIZED":
        return
    if row.qty is not None and row.qty != 1:
        raise _invalid("qty", "A serialized row is one unit.", "সিরিয়ালযুক্ত সারিতে একটিই ইউনিট।", "serialized_qty")
    others = session.lines.exclude(pk=row.pk).filter(serial_no=row.serial_no)
    if row.serial_no and any(effective(x, first)["item_id"] == item_id for x in others):
        raise _invalid("serial_no", "This serial is on the list.", "এই সিরিয়াল তালিকায় আছে।", "duplicate")


@transaction.atomic
def change_row(
    actor: User, organization: Organization, pk: uuid.UUID, line_id: uuid.UUID, fields: dict[str, Any]
) -> ScanLine:
    """Override one row's values; null or "" gives the row the first row's value again."""
    session = _locked(actor, organization, Direction.IN, pk)
    row = session.lines.filter(pk=line_id).first()
    if row is None:
        raise NotFoundError()
    _check_row(session, organization, fields)
    for name, value in fields.items():
        setattr(row, name, value if value is not None else ("" if name in ("lot_no", "serial_no") else None))
    _check_still_postable(session, organization, row)
    row.updated_by = actor
    row.save()
    return row


@transaction.atomic
def remove_row(actor: User, organization: Organization, direction: str, pk: uuid.UUID, line_id: uuid.UUID) -> None:
    session = _locked(actor, organization, direction, pk)
    row = session.lines.filter(pk=line_id).first()
    if row is None:
        raise NotFoundError()
    row.delete()


# --- posting -----------------------------------------------------------------------------------------------------


@transaction.atomic
def _recheck(actor: User, organization: Organization, pk: uuid.UUID) -> int:
    """Judge the valid scans again (stock moves while a session is open); how many changed. Kept even when the post
    is then refused."""
    session = _locked(actor, organization, Direction.OUT, pk)
    changed = 0
    rows = session.lines.filter(result=ScanResult.VALID)
    units = inventory_selectors.units(organization).in_bulk([x.unit_id for x in rows])
    reserved = inventory_selectors.reserved_units(organization, list(units))
    for row in rows:
        unit = units[row.unit_id]
        result, reason, note = _judge_out(session, unit, reserved)
        if result != ScanResult.VALID or row.location_id != unit.current_location_id:
            changed += result != ScanResult.VALID
            row.result, row.reason, row.note = result, reason, note
            row.location_id = unit.current_location_id
            row.save()
    return changed


def _out_lines(rows: Sequence[ScanLine], organization: Organization) -> list[drafts.DocumentLine]:
    units = inventory_selectors.units(organization).in_bulk([x.unit_id for x in rows])
    return [
        drafts.DocumentLine(
            item_id=units[x.unit_id].item_id,
            qty=Decimal(1),
            unit_id=x.unit_id,
            location_id=x.location_id,
            status_id=units[x.unit_id].status_id,
            identification_method=x.method,
            scanned_values=tuple(x.scanned_values),
        )
        for x in rows
    ]


def _in_lines(rows: Sequence[ScanLine], organization: Organization) -> list[drafts.DocumentLine]:
    """One line per unit of a serialized item; other rows of the same item, lot, place and cost are added up."""
    first = rows[0]
    serialized = set(
        masterdata_selectors.items(organization)
        .filter(pk__in={effective(x, first)["item_id"] for x in rows}, tracking_mode="SERIALIZED")
        .values_list("pk", flat=True)
    )
    grouped: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        values = effective(row, first)
        key: tuple[Any, ...] = tuple(values.values())
        if values["item_id"] in serialized:
            key += (row.pk,)
        line = grouped.setdefault(
            key, values | {"qty": Decimal(0), "serial_no": row.serial_no, "scans": [], "method": "MANUAL"}
        )
        line["qty"] += row.qty or Decimal(1)
        line["scans"] += row.scanned_values
        if row.method != "MANUAL":
            line["method"] = row.method
    return [
        drafts.DocumentLine(
            item_id=x["item_id"],
            qty=x["qty"],
            location_id=x["location_id"],
            lot_no=x["lot_no"],
            unit_cost=x["unit_cost"],
            serial_no=x["serial_no"],
            identification_method=x["method"],
            scanned_values=tuple(dict.fromkeys(x["scans"]))[:500],
        )
        for x in grouped.values()
    ]


def post(
    actor: User,
    organization: Organization,
    direction: str,
    pk: uuid.UUID,
    idempotency_key: str,
    *,
    exclude_invalid: bool = False,
) -> ScanSession:
    """Post the valid rows as one receipt or issue (the view replays a repeated key). 422
    `unresolved_scans` while invalid rows are on the list, unless they are to be left out; 422 `scans_changed` when a
    valid scan stopped being valid."""
    if direction == Direction.OUT and _recheck(actor, organization, pk):
        raise UnprocessableError(
            "Some scans are no longer valid. Look at the list, then post again.",
            message_bn="কিছু স্ক্যান আর বৈধ নেই। তালিকা দেখে আবার পোস্ট করুন।",
            code="scans_changed",
        )
    return _post(actor, organization, direction, pk, idempotency_key, exclude_invalid)


@transaction.atomic
def _post(
    actor: User,
    organization: Organization,
    direction: str,
    pk: uuid.UUID,
    key: str,
    exclude_invalid: bool,
) -> ScanSession:
    session = _locked(actor, organization, direction, pk)
    rows = list(session.lines.order_by("row_no"))
    valid = [x for x in rows if x.result == ScanResult.VALID]
    if len(valid) < len(rows) and not exclude_invalid:
        raise UnprocessableError(
            "Remove the invalid scans, or say that they are to be left out.",
            message_bn="অবৈধ স্ক্যান সরান, অথবা সেগুলো বাদ দিতে বলুন।",
            code="unresolved_scans",
        )
    if not valid:
        raise _invalid("lines", "There is nothing to post.", "পোস্ট করার কিছু নেই।", "required")
    _, kind = PERMISSIONS[Direction(direction)]
    header: dict[str, Any] = {"reference_no": session.number}
    if direction == Direction.IN:
        header["supplier_id"] = session.supplier_id
        lines = _in_lines(valid, organization)
    else:
        header["counterparty_id"] = session.counterparty_id
        lines = _out_lines(valid, organization)
    document = drafts.create(kind, actor, organization, session.warehouse_id, header, lines)
    document, _result = drafts.post(kind, actor, organization, document.pk, str(document.version), key)
    session.state, session.updated_by = SessionState.POSTED, actor
    session.document_id, session.document_number = document.pk, document.number
    session.save()
    return session
