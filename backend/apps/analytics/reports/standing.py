"""The standard report pack (8.5): what stands in the warehouses."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.utils import timezone

from apps.inventory import report_selectors as rows
from core.settings_registry import selectors as settings_registry

from .base import DATE, DATETIME, MONEY, NUMBER, QUANTITY, VALUE_VIEW, Column, ReportDefinition, ReportQuery
from .common import ALL_ACCESS, CATEGORY, DAYS, ITEM_SEARCH, item_columns, warehouse_columns
from .registry import register

DEFAULT_IDLE_DAYS = 90


def _valuation(query: ReportQuery) -> Any:
    return rows.stock_balance(query.organization, query.warehouse_ids, query.filters, combined=query.combined)


def _low_stock(query: ReportQuery) -> Any:
    return rows.low_stock(query.organization, query.warehouse_ids, query.filters)


def _near_expiry(query: ReportQuery) -> Any:
    days = query.filters.get("days") or int(
        settings_registry.get("inventory.expiry_alert_days", org=query.organization)
    )
    until = timezone.localdate() + timedelta(days=days)
    return rows.near_expiry(query.organization, query.warehouse_ids, query.filters, until)


def _held(query: ReportQuery) -> Any:
    return rows.held_stock(query.organization, query.warehouse_ids, query.filters)


def _slow(query: ReportQuery) -> Any:
    days = query.filters.get("days") or DEFAULT_IDLE_DAYS
    return rows.slow_moving(query.organization, query.warehouse_ids, query.filters, days)


def _ageing(query: ReportQuery) -> Any:
    return rows.stock_ageing(query.organization, query.warehouse_ids, query.filters)


def _money(key: str, en: str, bn: str, **more: Any) -> Column:
    return Column(key, en, bn, MONEY, permission=VALUE_VIEW, **more)


LOCATION = Column("location", "Location", "অবস্থান", source="location_code")
STATUS = Column("status", "Status", "অবস্থা", source="status", bilingual=True)

register(
    ReportDefinition(
        code="stock_valuation",
        en="Stock valuation",
        bn="মজুতের মূল্যায়ন",
        rows=_valuation,
        data_permission=VALUE_VIEW,
        columns=(
            *warehouse_columns(),
            Column("category", "Category", "শ্রেণি", source="category_name", bilingual=True),
            *item_columns(),
            Column("on_hand", "On hand", "হাতে আছে", QUANTITY, source="on_hand_sum"),
            _money("unit_cost", "Average cost", "গড় মূল্য"),
            _money("value", "Value", "মোট মূল্য", total=True),
        ),
        filters=(CATEGORY, ITEM_SEARCH),
        default_access=ALL_ACCESS,
    ),
    ReportDefinition(
        code="low_stock",
        en="Low stock and reorder",
        bn="কম মজুত ও পুনঃক্রয়",
        rows=_low_stock,
        supports_combined=False,
        columns=(
            *warehouse_columns(),
            *item_columns(),
            Column("available", "Available when warned", "সতর্কতার সময় ব্যবহারযোগ্য", QUANTITY),
            Column("reorder_point", "Reorder point", "পুনঃক্রয় সীমা", QUANTITY, source="point"),
            Column("reorder_qty", "Reorder quantity", "পুনঃক্রয় পরিমাণ", QUANTITY, source="order_qty"),
            Column("since", "Since", "কবে থেকে", DATETIME),
        ),
        filters=(CATEGORY, ITEM_SEARCH),
        default_access=ALL_ACCESS,
    ),
    ReportDefinition(
        code="near_expiry",
        en="Near expiry",
        bn="শীঘ্রই মেয়াদ শেষ",
        rows=_near_expiry,
        supports_combined=False,
        columns=(
            *warehouse_columns(),
            LOCATION,
            *item_columns(),
            Column("lot", "Lot", "লট", source="lot_number"),
            Column("expires", "Expires", "মেয়াদ শেষ", DATE),
            Column("days_left", "Days left", "বাকি দিন", NUMBER),
            STATUS,
            Column("qty", "Quantity", "পরিমাণ", QUANTITY),
        ),
        filters=(CATEGORY, ITEM_SEARCH, DAYS),
        default_access=ALL_ACCESS,
    ),
    ReportDefinition(
        code="held_stock",
        en="Damaged, quarantined and lost",
        bn="ক্ষতিগ্রস্ত, কোয়ারেন্টাইন ও হারানো",
        rows=_held,
        supports_combined=False,
        columns=(
            *warehouse_columns(),
            Column("status", "Status", "অবস্থা", source="status", bilingual=True),
            LOCATION,
            *item_columns(),
            Column("qty", "Quantity", "পরিমাণ", QUANTITY),
            _money("value", "Value", "মোট মূল্য", total=True),
        ),
        filters=(CATEGORY, ITEM_SEARCH),
        default_access=ALL_ACCESS,
    ),
    ReportDefinition(
        code="slow_moving",
        en="Slow-moving and non-moving stock",
        bn="ধীরগতির ও অচল মজুত",
        rows=_slow,
        supports_combined=False,
        columns=(
            *warehouse_columns(),
            *item_columns(),
            Column("on_hand", "On hand", "হাতে আছে", QUANTITY, source="qty"),
            _money("value", "Value", "মোট মূল্য", total=True),
            Column("last_issue", "Last issued", "সর্বশেষ প্রদান", DATETIME),
            Column("idle_days", "Days since", "কত দিন আগে", NUMBER),
        ),
        filters=(CATEGORY, ITEM_SEARCH, DAYS),
        default_access=ALL_ACCESS,
    ),
    ReportDefinition(
        code="stock_ageing",
        en="Stock ageing",
        bn="মজুতের বয়স",
        rows=_ageing,
        supports_combined=False,
        columns=(
            *warehouse_columns(),
            *item_columns(),
            Column("on_hand", "On hand", "হাতে আছে", QUANTITY, source="qty"),
            Column("age_30", "0-30 days", "০-৩০ দিন", QUANTITY),  # noqa: RUF001
            Column("age_90", "31-90 days", "৩১-৯০ দিন", QUANTITY),
            Column("age_180", "91-180 days", "৯১-১৮০ দিন", QUANTITY),
            Column("age_older", "Over 180 days", "১৮০ দিনের বেশি", QUANTITY),
        ),
        filters=(CATEGORY, ITEM_SEARCH),
        default_access=ALL_ACCESS,
    ),
)
