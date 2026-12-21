"""What a report is made of. A definition is code: a person chooses among its columns and filters, never writes a
query (concept §72)."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from core.organizations.models import Organization

TEXT, QUANTITY, MONEY, DATE, NUMBER, DATETIME = "text", "quantity", "money", "date", "number", "datetime"
STOCK_VIEW, VALUE_VIEW = "inventory.stock.view", "inventory.stock.view_value"


@dataclass(frozen=True)
class Column:
    key: str
    en: str
    bn: str
    type: str = TEXT
    default: bool = True
    source: str = ""  # the row's key, when it is not the column's
    bilingual: bool = False  # the row has `<source>_en` and `<source>_bn`
    total: bool = False  # adds up to a meaningful sum over different rows
    permission: str | None = None  # shown only to who holds it for every warehouse counted
    per_warehouse: bool = False  # left out of the combined report

    def value(self, row: Mapping[str, Any], language: str) -> Any:
        source = self.source or self.key
        if not self.bilingual:
            return row.get(source)
        own = row.get(f"{source}_bn") if language == "bn" else None
        return own or row.get(f"{source}_en")

    def title(self, language: str) -> str:
        return self.bn if language == "bn" else self.en


@dataclass(frozen=True)
class Filter:
    key: str  # "category", "search", "date_from", ...
    en: str
    bn: str
    type: str  # "category" | "item" | "text" | "date" | "days" | "choice"
    required: bool = False
    choices: tuple[tuple[str, str, str], ...] = ()  # value, English, Bangla


@dataclass(frozen=True)
class ReportQuery:
    """One run: the warehouses are the concrete ones the caller may see and asked for."""

    organization: Organization
    warehouse_ids: tuple[uuid.UUID, ...]
    filters: Mapping[str, Any]
    combined: bool


@dataclass(frozen=True)
class ReportDefinition:
    code: str
    en: str
    bn: str
    columns: tuple[Column, ...]
    rows: Callable[[ReportQuery], Any]  # an ordered values queryset (or a list); the warehouse order comes first
    filters: tuple[Filter, ...] = ()
    supports_combined: bool = True
    # False: not about warehouses (audit). Such a report needs `data_permission` for the whole organization.
    warehouse_based: bool = True
    default_days: int = 30  # the period of a report with date filters when none is given
    data_permission: str = STOCK_VIEW
    # role code -> actions a seeded role has until the organization says otherwise
    default_access: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def title(self, language: str) -> str:
        return self.bn if language == "bn" else self.en

    def column(self, key: str) -> Column | None:
        return next((c for c in self.columns if c.key == key), None)
