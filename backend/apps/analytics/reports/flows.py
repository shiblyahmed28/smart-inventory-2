"""The standard report pack (8.5): what moved."""

from __future__ import annotations

from typing import Any

from apps.inventory import report_selectors as rows
from apps.inventory.report_selectors import ISSUE, OPENING, RECEIPT
from apps.masterdata.models import PartyType

from .base import DATETIME, MONEY, QUANTITY, VALUE_VIEW, Column, Filter, ReportDefinition, ReportQuery
from .common import ALL_ACCESS, CATEGORY, DATE_FROM, DATE_TO, ITEM_SEARCH, item_columns, warehouse_columns
from .registry import register

LONG = 3 * 366  # an opening statement is asked for years later

RECEIVER_FILTERS = (
    Filter(
        "receiver_type", "Receiver type", "গ্রহীতার ধরন", "choice",
        choices=tuple((t.value, str(t.label), rows.RECEIVER_BN[t]) for t in PartyType),
    ),
    Filter("department", "Department", "বিভাগ", "text"),
    Filter("purpose", "Purpose", "উদ্দেশ্য", "text"),
)  # fmt: skip


def _ledger(query: ReportQuery) -> Any:
    return rows.item_ledger(query.organization, query.warehouse_ids, query.filters)


def _movements(query: ReportQuery) -> Any:
    return rows.movement_register(query.organization, query.warehouse_ids, query.filters)


def _lines(txn_type: str) -> Any:
    def run(query: ReportQuery) -> Any:
        return rows.document_lines_register(query.organization, query.warehouse_ids, query.filters, txn_type)

    return run


def _transfers(query: ReportQuery) -> Any:
    return rows.transfers_register(query.organization, query.warehouse_ids, query.filters)


DATE = Column("date", "Date", "তারিখ", DATETIME, source="posted_at")
NUMBER = Column("number", "Document", "ডকুমেন্ট")
TYPE = Column("type", "Type", "ধরন", bilingual=True)
UNIT_COST = Column("unit_cost", "Unit cost", "একক মূল্য", MONEY, permission=VALUE_VIEW)
VALUE = Column("value", "Value", "মোট মূল্য", MONEY, total=True, permission=VALUE_VIEW)
QTY = Column("qty", "Quantity", "পরিমাণ", QUANTITY)
PERIOD = (DATE_FROM, DATE_TO)

register(
    ReportDefinition(
        code="item_ledger",
        en="Item ledger (bin card)",
        bn="পণ্যের খতিয়ান (বিন কার্ড)",
        rows=_ledger,
        supports_combined=False,
        columns=(
            *warehouse_columns(),
            DATE,
            NUMBER,
            TYPE,
            Column("qty_in", "In", "জমা", QUANTITY),
            Column("qty_out", "Out", "খরচ", QUANTITY),
            Column("balance", "Balance", "স্থিতি", QUANTITY),
            Column("unit", "Unit", "একক", source="unit_code"),
        ),
        filters=(Filter("item", "Item", "পণ্য", "item", required=True), *PERIOD),
        default_access=ALL_ACCESS,
    ),
    ReportDefinition(
        code="movement_register",
        en="Movement register",
        bn="চলাচল রেজিস্টার",
        rows=_movements,
        supports_combined=False,
        columns=(
            DATE,
            NUMBER,
            TYPE,
            *warehouse_columns(),
            Column("location", "Location", "অবস্থান", source="location_code"),
            *item_columns(),
            Column("status", "Status", "অবস্থা", source="status", bilingual=True),
            QTY,
            VALUE,
        ),
        filters=(*PERIOD, CATEGORY, ITEM_SEARCH),
        default_access=ALL_ACCESS,
    ),
    ReportDefinition(
        code="receipts_register",
        en="Receipts register",
        bn="গ্রহণ রেজিস্টার",
        rows=_lines(RECEIPT),
        supports_combined=False,
        columns=(
            DATE,
            NUMBER,
            *warehouse_columns(),
            *item_columns(),
            QTY,
            UNIT_COST,
            VALUE,
            Column("supplier", "Supplier", "সরবরাহকারী"),
            Column("reference", "Reference", "সূত্র"),
        ),
        filters=(*PERIOD, CATEGORY, ITEM_SEARCH),
        default_access=ALL_ACCESS,
    ),
    ReportDefinition(
        code="issues_register",
        en="Issues register",
        bn="প্রদান রেজিস্টার",
        rows=_lines(ISSUE),
        supports_combined=False,
        columns=(
            DATE,
            NUMBER,
            *warehouse_columns(),
            *item_columns(),
            QTY,
            UNIT_COST,
            VALUE,
            Column("receiver", "Receiver", "গ্রহীতা", bilingual=True),
            Column("receiver_type", "Receiver type", "গ্রহীতার ধরন", bilingual=True),
            Column("department", "Department", "বিভাগ", bilingual=True),
            Column("purpose", "Purpose", "উদ্দেশ্য"),
        ),
        filters=(*PERIOD, CATEGORY, ITEM_SEARCH, *RECEIVER_FILTERS),
        default_access=ALL_ACCESS,
    ),
    ReportDefinition(
        code="transfers",
        en="Transfers and in transit",
        bn="স্থানান্তর ও পথে থাকা",
        rows=_transfers,
        supports_combined=False,
        default_days=90,
        columns=(
            Column("number", "Transfer", "স্থানান্তর"),
            Column("status", "Status", "অবস্থা", source="status", bilingual=True),
            Column("source", "From", "উৎস"),
            Column("destination", "To", "গন্তব্য"),
            *item_columns(),
            Column("qty", "Quantity", "পরিমাণ", QUANTITY, source="line_qty"),
            Column("dispatched", "Dispatched", "প্রেরিত", QUANTITY),
            Column("received", "Received", "গৃহীত", QUANTITY),
            Column("in_transit", "In transit", "পথে", QUANTITY),
        ),
        filters=(*PERIOD, CATEGORY, ITEM_SEARCH),
        default_access=ALL_ACCESS,
    ),
    ReportDefinition(
        code="opening_statement",
        en="Opening stock statement",
        bn="প্রারম্ভিক মজুত বিবরণী",
        rows=_lines(OPENING),
        supports_combined=False,
        default_days=LONG,
        columns=(
            DATE,
            NUMBER,
            *warehouse_columns(),
            *item_columns(),
            QTY,
            UNIT_COST,
            VALUE,
        ),
        filters=(*PERIOD, CATEGORY, ITEM_SEARCH),
        default_access=ALL_ACCESS,
    ),
)
