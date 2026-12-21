"""The header search (8.6): a few of each kind of thing the person may see. Read only. FUTURE(13.4): the advanced
search page and saved searches."""

from __future__ import annotations

import uuid
from typing import Any

from apps.inventory import search_selectors as stock
from apps.masterdata import selectors as masterdata
from apps.warehouses import selectors as warehouses
from core.accounts.models import User
from core.common.exceptions import PermissionDeniedError
from core.organizations.models import Organization
from core.rbac.selectors import effective_scope

ITEM_VIEW = "masterdata.item.view"
STOCK_VIEW = "inventory.stock.view"
WAREHOUSE_VIEW = "warehouses.warehouse.view"
PER_TYPE = 5


def _reach(user: User, organization: Organization, permission: str) -> set[uuid.UUID]:
    scope = effective_scope(user, organization, permission)
    if not scope.granted:
        return set()
    every = set(warehouses.warehouses(organization).values_list("pk", flat=True))
    return every if scope.everything else every & scope.warehouse_ids


def _hit(path: str, code: str, name_en: str = "", name_bn: str = "", note: str = "") -> dict[str, Any]:
    return {"path": path, "code": code, "name_en": name_en, "name_bn": name_bn, "note": note}


def ensure_may(user: User, organization: Organization) -> None:
    """403 for who may search nothing at all."""
    if not any(effective_scope(user, organization, code).granted for code in (ITEM_VIEW, STOCK_VIEW, WAREHOUSE_VIEW)):
        raise PermissionDeniedError()


def search(user: User, organization: Organization, term: str) -> list[dict[str, Any]]:
    """[{type, results}] for the kinds with something to show."""
    items_allowed = effective_scope(user, organization, ITEM_VIEW).granted
    stock_in = _reach(user, organization, STOCK_VIEW)
    places_in = _reach(user, organization, WAREHOUSE_VIEW)
    groups: list[tuple[str, list[dict[str, Any]]]] = []
    if items_allowed:
        found = masterdata.search_items(masterdata.items(organization), term).order_by("code")[:PER_TYPE]
        groups.append(("items", [_hit(f"/items/{x.pk}", x.code, x.name_en, x.name_bn) for x in found]))
    if stock_in:
        groups.append(
            (
                "units",
                [
                    _hit(f"/stock/units/{u.pk}", u.oid, u.item.name_en, u.item.name_bn, u.serial_no)
                    for u in stock.units(organization, stock_in, term, PER_TYPE)
                ],
            )
        )
        groups.append(
            (
                "lots",
                [
                    _hit(f"/stock/ledger?lot={x.pk}", x.lot_no, x.item.name_en, x.item.name_bn, x.item.code)
                    for x in stock.lots(organization, stock_in, term, PER_TYPE)
                ],
            )
        )
        documents = stock.documents(organization, stock_in, term, PER_TYPE)
        groups.append(("documents", [_hit(path, number, note=code) for number, path, code in documents]))
    if places_in:
        places = (
            warehouses.locations(organization)
            .filter(warehouse_id__in=places_in, full_code__icontains=term, is_active=True)
            .select_related("warehouse")
            .order_by("warehouse__code", "full_code")[:PER_TYPE]
        )
        groups.append(
            (
                "locations",
                [
                    _hit(f"/warehouses/{x.warehouse_id}", x.full_code, x.name_en, x.name_bn, x.warehouse.code)
                    for x in places
                ],
            )
        )
    return [{"type": kind, "results": results} for kind, results in groups if results]
