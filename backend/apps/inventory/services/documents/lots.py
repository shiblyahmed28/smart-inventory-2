"""Lot capture on incoming stock: a line names a lot by id, or by its number (created when it has none yet)."""

from __future__ import annotations

import uuid
from datetime import date

from core.accounts.models import User
from core.common.exceptions import ValidationFailed
from core.organizations.models import Organization

from ... import selectors
from ...models import InventoryLot
from .. import units


def _invalid(field: str, en: str, bn: str, code: str) -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def lot_id(
    actor: User,
    organization: Organization,
    number: int,
    item_id: uuid.UUID,
    *,
    lot: uuid.UUID | None,
    lot_no: str,
    mfg_date: date | None,
    expiry_date: date | None,
    supplier_id: uuid.UUID | None = None,
) -> uuid.UUID | None:
    """The lot of line `number`. 400 `required` for dates without a lot number, `lot_date_differs` when the lot that
    has this number carries another date."""
    lot_no = lot_no.strip()
    if not lot_no:
        if lot is None and (mfg_date or expiry_date):
            raise _invalid(
                f"lines[{number}].lot_no", "Dates belong to a lot: enter its number.", "লট নম্বর দিন।", "required"
            )
        return lot
    found: InventoryLot | None = selectors.lots(organization).filter(item_id=item_id, lot_no=lot_no).first()
    if found is None:
        data = {"item": item_id, "lot_no": lot_no, "mfg_date": mfg_date, "expiry_date": expiry_date}
        if supplier_id is not None:
            data["supplier"] = supplier_id
        return units.create_lot(actor, organization, data).pk
    for name, given in (("mfg_date", mfg_date), ("expiry_date", expiry_date)):
        if given is not None and given != getattr(found, name):
            raise _invalid(
                f"lines[{number}].{name}",
                f"Lot {lot_no} already exists with another date.",
                f"{lot_no} লটটি অন্য তারিখসহ আগে থেকেই আছে।",
                "lot_date_differs",
            )
    return found.pk
