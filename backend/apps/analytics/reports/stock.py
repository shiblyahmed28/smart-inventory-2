"""The sample report that proves the engine: stock balance."""

from __future__ import annotations

from typing import Any

from apps.inventory import report_selectors

from .base import MONEY, QUANTITY, VALUE_VIEW, Column, ReportDefinition, ReportQuery
from .common import ALL_ACCESS, CATEGORY, ITEM_SEARCH
from .registry import register


def _stock_balance(query: ReportQuery) -> Any:
    return report_selectors.stock_balance(
        query.organization, query.warehouse_ids, query.filters, combined=query.combined
    )


register(
    ReportDefinition(
        code="stock_balance",
        en="Stock balance",
        bn="মজুত স্থিতি",
        rows=_stock_balance,
        columns=(
            Column("warehouse", "Warehouse", "গুদাম", source="warehouse_code", per_warehouse=True),
            Column(
                "warehouse_name", "Warehouse name", "গুদামের নাম", bilingual=True, default=False, per_warehouse=True
            ),
            Column("sku", "Item code", "পণ্যের কোড"),
            Column("item_name", "Item", "পণ্য", bilingual=True),
            Column("category", "Category", "শ্রেণি", source="category_name", bilingual=True, default=False),
            Column("unit", "Unit", "একক", source="unit_code"),
            Column("on_hand", "On hand", "হাতে আছে", QUANTITY, source="on_hand_sum"),
            Column("reserved", "Reserved", "সংরক্ষিত", QUANTITY, source="reserved_sum"),
            Column("unrestricted", "Unrestricted", "ব্যবহারযোগ্য", QUANTITY, source="state_unrestricted"),
            Column(
                "quality_inspection", "Quality inspection", "মান পরিদর্শন", QUANTITY, source="state_quality_inspection"
            ),
            Column("blocked", "Blocked", "আটকানো", QUANTITY, source="state_blocked"),
            Column("returns", "Returns", "ফেরত", QUANTITY, source="state_returns"),
            Column("in_transfer", "In transfer", "স্থানান্তরাধীন", QUANTITY, source="state_in_transfer"),
            Column("available", "Available", "ব্যবহারযোগ্য", QUANTITY, default=False),
            Column("unit_cost", "Average cost", "গড় মূল্য", MONEY, default=False, permission=VALUE_VIEW),
            Column("value", "Value", "মোট মূল্য", MONEY, total=True, permission=VALUE_VIEW),
        ),
        filters=(CATEGORY, ITEM_SEARCH),
        default_access=ALL_ACCESS,
    )
)
