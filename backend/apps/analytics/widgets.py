"""The widget registry (8.1): what a dashboard can show, who may see it and where its numbers come from."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from apps.inventory import dashboard_selectors as stock
from apps.masterdata import selectors as masterdata
from apps.workflow import selectors as requisition_rows
from core.organizations.models import Organization
from core.settings_registry import selectors as settings_selectors

VIEW = "analytics.dashboard.view"
MANAGEMENT = "analytics.dashboard.management_view"
KPI, CHART, LIST = "kpi", "chart", "list"
MONTHLY_AFTER_DAYS = 62
TOP = 10


@dataclass(frozen=True)
class Context:
    """What one widget is asked for. `warehouse_ids` are the concrete warehouses the caller may see and asked for;
    `values` says whether money may be shown for all of them."""

    organization: Organization
    warehouse_ids: tuple[uuid.UUID, ...]
    values: bool
    date_from: date
    date_to: date
    today: date
    category: uuid.UUID | None

    def stock(self) -> Any:
        return stock.stock(self.organization, self.warehouse_ids, self.category)

    def money(self, amount: Decimal | None) -> str | None:
        return f"{amount or 0:.2f}" if self.values else None


@dataclass(frozen=True)
class Widget:
    code: str
    title_en: str
    title_bn: str
    kind: str
    permission: str
    data: Callable[[Context], dict[str, Any]]
    params: tuple[str, ...] = ("warehouse", "category")
    size: tuple[int, int] = (3, 2)  # width of 12 columns, height in rows


def _qty(value: Decimal) -> str:
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _number(value: int) -> dict[str, Any]:
    return {"value": value}


def _named(row: Any) -> dict[str, str]:
    return {"code": row.code, "name_en": row.name_en, "name_bn": row.name_bn}


def stock_value(c: Context) -> dict[str, Any]:
    return {"value": c.money(stock.value(c.stock()) if c.values else None)}


def items_in_stock(c: Context) -> dict[str, Any]:
    return _number(stock.items_in_stock(c.stock()))


def warehouses(c: Context) -> dict[str, Any]:
    return _number(len(c.warehouse_ids))


def low_stock_count(c: Context) -> dict[str, Any]:
    return _number(stock.low_stock(c.organization, c.warehouse_ids, c.category).count())


def critical_count(c: Context) -> dict[str, Any]:
    return _number(stock.critical(stock.low_stock(c.organization, c.warehouse_ids, c.category)))


def near_expiry(c: Context) -> dict[str, Any]:
    days = int(settings_selectors.get("inventory.expiry_alert_days", org=c.organization))
    return {"value": stock.expiring_lots(c.stock(), c.today + timedelta(days=days)), "days": days}


def pending_approvals(c: Context) -> dict[str, Any]:
    requisitions = requisition_rows.waiting_count(c.organization, c.warehouse_ids)
    return _number(stock.transfers_waiting(c.organization, c.warehouse_ids) + requisitions)


def in_transit(c: Context) -> dict[str, Any]:
    return _number(stock.transfers_in_transit(c.organization, c.warehouse_ids))


def _today(c: Context, kind: str) -> dict[str, Any]:
    return _number(stock.flow_counts(c.organization, c.warehouse_ids, c.today, c.today, c.category)[kind])


def receipts_today(c: Context) -> dict[str, Any]:
    return _today(c, "RECEIPT")


def issues_today(c: Context) -> dict[str, Any]:
    return _today(c, "ISSUE")


def held_back(c: Context) -> dict[str, Any]:
    return _number(stock.with_statuses(c.stock(), ("DAMAGED", "QUARANTINED")))


def _buckets(c: Context) -> tuple[bool, list[date]]:
    monthly = (c.date_to - c.date_from).days > MONTHLY_AFTER_DAYS
    days, at = [], c.date_from.replace(day=1) if monthly else c.date_from
    while at <= c.date_to:
        days.append(at)
        at = (at.replace(day=28) + timedelta(days=4)).replace(day=1) if monthly else at + timedelta(days=1)
    return monthly, days


def _trend(c: Context, field: str) -> dict[str, Any]:
    monthly, days = _buckets(c)
    rows = stock.trend(c.organization, c.warehouse_ids, c.date_from, c.date_to, c.category, monthly=monthly)
    found = {(row["bucket"].date(), row["kind"]): row[field] for row in rows}
    points = []
    for day in days:
        receipts, issues = found.get((day, "RECEIPT"), 0), found.get((day, "ISSUE"), 0)
        if field == "value":
            # an issue takes value out: its movements are negative
            points.append({"date": day.isoformat(), "receipts": c.money(Decimal(receipts)),
                           "issues": c.money(-Decimal(issues))})  # fmt: skip
        else:
            points.append({"date": day.isoformat(), "receipts": receipts, "issues": issues})
    return {"bucket": "month" if monthly else "day", "points": points}


def receipts_issues_trend(c: Context) -> dict[str, Any]:
    return _trend(c, "lines")


def value_trend(c: Context) -> dict[str, Any]:
    if not c.values:
        return {"bucket": "day", "points": [], "hidden": True}
    return _trend(c, "value")


def stock_by_warehouse(c: Context) -> dict[str, Any]:
    return {
        "rows": [
            {
                "id": str(x["warehouse_id"]), "code": x["warehouse__code"], "name_en": x["warehouse__name_en"],
                "name_bn": x["warehouse__name_bn"], "items": x["items"], "value": c.money(x["value"]),
            }
            for x in stock.by_warehouse(c.stock())
        ]
    }  # fmt: skip


def stock_by_category(c: Context) -> dict[str, Any]:
    """Added up under the top category of each branch."""
    tree = {x.pk: x for x in masterdata.categories(c.organization)}
    totals: dict[uuid.UUID, list[Any]] = {}
    for row in stock.by_category(c.stock()):
        top = tree[row["item__category_id"]]
        while top.parent_id is not None:
            top = tree[top.parent_id]
        sums = totals.setdefault(top.pk, [0, Decimal(0)])
        sums[0] += row["items"]
        sums[1] += row["value"] or Decimal(0)
    ordered = sorted(totals, key=lambda pk: tree[pk].code)
    return {
        "rows": [
            {"id": str(pk), **_named(tree[pk]), "items": totals[pk][0], "value": c.money(totals[pk][1])}
            for pk in ordered
        ]
    }


def _issued(c: Context) -> list[dict[str, Any]]:
    return stock.issued_items(c.organization, c.warehouse_ids, c.date_from, c.date_to, c.category)


def top_issued_items(c: Context) -> dict[str, Any]:
    rows = sorted(_issued(c), key=lambda x: (-x["lines"], x["item__code"]))[:TOP]
    return {
        "rows": [
            {
                "id": str(x["item_id"]), "code": x["item__code"], "name_en": x["item__name_en"],
                "name_bn": x["item__name_bn"], "lines": x["lines"], "qty": _qty(x["qty"]),
                "uom": x["item__base_uom__code"], "value": c.money(x["value"]),
            }
            for x in rows
        ]
    }  # fmt: skip


def abc_split(c: Context) -> dict[str, Any]:
    """By the value issued in the period: A makes up the first 80 %, B the next 15 %, C the rest."""
    if not c.values:
        return {"rows": [], "hidden": True}
    amounts = sorted((x["value"] for x in _issued(c) if x["value"] > 0), reverse=True)
    total, running = sum(amounts, Decimal(0)), Decimal(0)
    counts, sums = dict.fromkeys("ABC", 0), dict.fromkeys("ABC", Decimal(0))
    for amount in amounts:
        share = running / total  # where the item starts, so the biggest is always an A
        name = "A" if share < Decimal("0.80") else "B" if share < Decimal("0.95") else "C"
        running += amount
        counts[name] += 1
        sums[name] += amount
    return {"rows": [{"class": k, "items": counts[k], "value": c.money(sums[k])} for k in "ABC"]}


def low_stock_list(c: Context) -> dict[str, Any]:
    rows = stock.low_stock(c.organization, c.warehouse_ids, c.category)[:TOP]
    return {
        "rows": [
            {
                "id": str(x.pk), "item": str(x.item_id), **_named(x.item), "warehouse": x.warehouse.code,
                "available": _qty(x.available_at_trigger), "reorder_point": _qty(x.reorder_point),
                "uom": x.item.base_uom.code, "state": x.state,
            }
            for x in rows
        ]
    }  # fmt: skip


def recent_activity(c: Context) -> dict[str, Any]:
    rows = stock.recent(c.organization, c.warehouse_ids, c.category)
    return {
        "rows": [
            {
                "id": str(x.pk), "number": x.number, "type": x.txn_type, "state": x.state,
                "warehouse": x.warehouse.code, "posted_at": x.posted_at.isoformat() if x.posted_at else None,
                "posted_by": (x.posted_by.display_name or x.posted_by.username) if x.posted_by else "",
            }
            for x in rows
        ]
    }  # fmt: skip


RANGE = ("date_from", "date_to", "warehouse", "category")

# FUTURE(15.2): AI widgets register here like any other (read only, filtered by the caller's scope).
# FUTURE(unplanned): a builder for a person's own widgets; today every widget is code (D-073).
WIDGETS: dict[str, Widget] = {
    w.code: w
    for w in (
        Widget("items_in_stock", "Items in stock", "মজুতে থাকা পণ্য", KPI, VIEW, items_in_stock),
        Widget("warehouses", "Warehouses", "গুদাম", KPI, VIEW, warehouses, ("warehouse",)),
        Widget("low_stock_count", "Low stock", "কম মজুত", KPI, VIEW, low_stock_count),
        Widget("critical_count", "Out of stock", "মজুত শেষ", KPI, VIEW, critical_count),
        Widget("near_expiry", "Expiring soon", "শীঘ্রই মেয়াদ শেষ", KPI, VIEW, near_expiry),
        Widget("held_back", "Damaged or quarantined", "নষ্ট বা আটক", KPI, VIEW, held_back),
        Widget("pending_approvals", "Waiting for approval", "অনুমোদনের অপেক্ষায়", KPI, VIEW, pending_approvals,
               ("warehouse",)),
        Widget("in_transit", "Transfers on the way", "পথে থাকা স্থানান্তর", KPI, VIEW, in_transit, ("warehouse",)),
        Widget("receipts_today", "Receipts today", "আজকের গ্রহণ", KPI, VIEW, receipts_today),
        Widget("issues_today", "Issues today", "আজকের প্রদান", KPI, VIEW, issues_today),
        Widget("receipts_issues_trend", "Receipts and issues", "গ্রহণ ও প্রদান", CHART, VIEW,
               receipts_issues_trend, RANGE, (8, 5)),
        Widget("stock_by_warehouse", "Stock by warehouse", "গুদাম অনুযায়ী মজুত", CHART, VIEW,
               stock_by_warehouse, size=(4, 5)),
        Widget("low_stock", "Items to reorder", "পুনঃক্রয় দরকার", LIST, VIEW, low_stock_list, size=(6, 5)),
        Widget("recent_activity", "Recent activity", "সাম্প্রতিক কার্যক্রম", LIST, VIEW, recent_activity,
               size=(6, 5)),
        Widget("stock_value", "Stock value", "মজুতের মূল্য", KPI, MANAGEMENT, stock_value),
        Widget("value_trend", "Value received and issued", "গ্রহণ ও প্রদানের মূল্য", CHART, MANAGEMENT,
               value_trend, RANGE, (8, 5)),
        Widget("stock_by_category", "Stock by category", "শ্রেণি অনুযায়ী মজুত", CHART, MANAGEMENT,
               stock_by_category, size=(4, 5)),
        Widget("top_issued_items", "Most issued items", "সবচেয়ে বেশি প্রদত্ত পণ্য", LIST, MANAGEMENT,
               top_issued_items, RANGE, (8, 5)),
        Widget("abc_split", "ABC split by issue value", "প্রদান মূল্যে ABC বিভাজন", CHART, MANAGEMENT, abc_split,
               RANGE, (4, 5)),
    )
}  # fmt: skip


@dataclass(frozen=True)
class Dashboard:
    code: str
    title_en: str
    title_bn: str
    permission: str
    widgets: tuple[str, ...]


DASHBOARDS: dict[str, Dashboard] = {
    d.code: d
    for d in (
        Dashboard(
            "operational", "Operations", "কার্যক্রম", VIEW,
            tuple(code for code, w in WIDGETS.items() if w.permission == VIEW),
        ),
        Dashboard(
            "management", "Management", "ব্যবস্থাপনা", MANAGEMENT,
            ("stock_value", "items_in_stock", "low_stock_count", "pending_approvals", "value_trend",
             "stock_by_category", "stock_by_warehouse", "top_issued_items", "abc_split"),
        ),
    )
}  # fmt: skip


def default_layout(dashboard: Dashboard) -> list[dict[str, Any]]:
    """The widgets left to right, a new row when the next one does not fit. A row that is not full is stretched to
    twelve columns, so no hole is left for a later card to slip into."""
    rows: list[list[str]] = [[]]
    for code in dashboard.widgets:
        if sum(WIDGETS[x].size[0] for x in rows[-1]) + WIDGETS[code].size[0] > 12:
            rows.append([])
        rows[-1].append(code)
    placed, y = [], 0
    for row in rows:
        spare, extra = divmod(12 - sum(WIDGETS[x].size[0] for x in row), len(row))
        x = 0
        for number, code in enumerate(row):
            width = WIDGETS[code].size[0] + spare + (1 if number < extra else 0)
            placed.append({"code": code, "x": x, "y": y, "w": width, "h": WIDGETS[code].size[1], "hidden": False})
            x += width
        y += max(WIDGETS[code].size[1] for code in row)
    return placed
