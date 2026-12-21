"""Columns, filters and default access that several reports share."""

from __future__ import annotations

from .base import Column, Filter

VIEW_ONLY = ("view",)
ALL = ("view", "export_pdf", "export_xlsx", "export_csv")
ALL_ACCESS = {
    "ORG_ADMIN": ALL,
    "STORE_INCHARGE": ALL,
    "SUPERVISOR": ALL,
    "MANAGEMENT": ALL,
    "AUDITOR": VIEW_ONLY,
    "STORE_KEEPER": VIEW_ONLY,
}

CATEGORY = Filter("category", "Category", "শ্রেণি", "category")
ITEM_SEARCH = Filter("search", "Item code or name", "পণ্যের কোড বা নাম", "text")
DATE_FROM = Filter("date_from", "From", "শুরু", "date")
DATE_TO = Filter("date_to", "To", "শেষ", "date")
DAYS = Filter("days", "Days", "দিন", "days")


def warehouse_columns() -> tuple[Column, ...]:
    return (
        Column("warehouse", "Warehouse", "গুদাম", source="warehouse_code", per_warehouse=True),
        Column("warehouse_name", "Warehouse name", "গুদামের নাম", bilingual=True, default=False, per_warehouse=True),
    )


def item_columns() -> tuple[Column, ...]:
    return (
        Column("sku", "Item code", "পণ্যের কোড"),
        Column("item_name", "Item", "পণ্য", bilingual=True),
        Column("unit", "Unit", "একক", source="unit_code"),
    )
