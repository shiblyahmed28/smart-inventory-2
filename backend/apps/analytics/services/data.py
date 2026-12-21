"""One widget's numbers for one person and one set of filters, kept for a minute (8.1)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, timedelta
from typing import Any

from django.core.cache import cache
from django.utils import timezone

from apps.warehouses import selectors as warehouses
from core.accounts.models import User
from core.common.exceptions import NotFoundError, ValidationFailed
from core.organizations.models import Organization
from core.rbac.scope import Scope
from core.rbac.selectors import effective_scope

from .. import widgets

CACHE_SECONDS = 60
DEFAULT_DAYS = 30
MAX_DAYS = 3 * 366
STOCK, VALUE = "inventory.stock.view", "inventory.stock.view_value"


def _reached(scope: Scope, everywhere: set[uuid.UUID]) -> set[uuid.UUID]:
    if not scope.granted:
        return set()
    return set(everywhere) if scope.everything else everywhere & scope.warehouse_ids


def visible_warehouses(actor: User, organization: Organization, permission: str) -> set[uuid.UUID]:
    """Where the person has both the dashboard permission and sight of the stock."""
    everywhere = set(warehouses.warehouses(organization).values_list("pk", flat=True))
    return _reached(effective_scope(actor, organization, permission), everywhere) & _reached(
        effective_scope(actor, organization, STOCK), everywhere
    )


def context(
    actor: User, organization: Organization, widget: widgets.Widget, filters: dict[str, Any]
) -> widgets.Context:
    """404 for a warehouse outside what the person sees, or a category of nobody here."""
    visible = visible_warehouses(actor, organization, widget.permission)
    asked = set(filters.get("warehouses") or ())
    if asked - visible:
        raise NotFoundError()
    chosen = asked or visible
    category = filters.get("category")
    if category and not widgets.masterdata.categories(organization).filter(pk=category).exists():
        raise NotFoundError()
    today = timezone.localdate()
    date_to: date = filters.get("date_to") or today
    date_from: date = filters.get("date_from") or date_to - timedelta(days=DEFAULT_DAYS - 1)
    if not 0 <= (date_to - date_from).days <= MAX_DAYS:
        message = "The period runs forwards and covers at most three years."
        raise ValidationFailed(
            message,
            message_bn="সময়সীমা সামনের দিকে যায় এবং সর্বোচ্চ তিন বছর।",
            details=[{"field": "date_from", "code": "invalid", "message": message}],
        )
    priced = _reached(effective_scope(actor, organization, VALUE), chosen)
    return widgets.Context(
        organization=organization,
        warehouse_ids=tuple(sorted(chosen)),
        values=priced == chosen,  # one hidden warehouse hides the sum, or it could be worked out
        date_from=date_from,
        date_to=date_to,
        today=today,
        category=category,
    )


def cache_key(widget: str, c: widgets.Context) -> str:
    """Of what decides the numbers: two people who see the same share it, a change of scope gives another."""
    parts = [
        [str(x) for x in c.warehouse_ids], c.values, str(c.date_from), str(c.date_to), str(c.today),
        str(c.category or ""),
    ]  # fmt: skip
    digest = hashlib.sha256(json.dumps(parts).encode()).hexdigest()
    return f"dashboard:{c.organization.pk}:{widget}:{digest}"


def widget_data(actor: User, organization: Organization, code: str, filters: dict[str, Any]) -> dict[str, Any]:
    widget = widgets.WIDGETS[code]
    c = context(actor, organization, widget, filters)
    key = cache_key(code, c)
    found: dict[str, Any] | None = cache.get(key)
    if found is None:
        found = {
            "code": code,
            "kind": widget.kind,
            "date_from": c.date_from.isoformat(),
            "date_to": c.date_to.isoformat(),
            "warehouses": len(c.warehouse_ids),
            "data": widget.data(c),
        }
        cache.set(key, found, CACHE_SECONDS)
    return found
