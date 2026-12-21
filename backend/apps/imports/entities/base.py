"""What every importable kind of master data provides (3.5). An entity turns a row of text cells into a plan (create,
change, or leave alone) and carries it out by calling the **same services** the screens call, so every rule of the UI
(codes, units that must convert, locked fields, custom field types, audit) holds for an import too."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from core.accounts.models import User
from core.organizations.models import Organization

BOOL_TRUE = {"yes", "y", "true", "1", "হ্যাঁ", "হা"}
BOOL_FALSE = {"no", "n", "false", "0", "না"}
MULTI_SEPARATOR = "|"
# what a batch entity did with some rows: their numbers, the record they went into, or why they were refused
type BatchResult = tuple[list[int], uuid.UUID | None, Exception | None]


@dataclass(frozen=True)
class Column:
    """One column of the sheet. `key` is what the code uses; the header shows `en / bn`, and any of the three is
    accepted when a file is read."""

    key: str
    en: str
    bn: str
    kind: str = "text"  # text, code, bool, int, decimal, date, enum, multi, ref
    required: bool = False  # the column must be in the file (and filled in on every row)
    choices: tuple[str, ...] = ()  # for enum
    ref: str = ""  # for ref: the lookup list (uom, category, item_type, brand, manufacturer, item, ...)
    example: str = ""
    help_en: str = ""
    help_bn: str = ""
    list_name: str = ""  # a list of allowed values to offer in the sheet (see Entity.lists)

    @property
    def header(self) -> str:
        return f"{self.en} / {self.bn}"


class CellError(Exception):
    """One cell is wrong. `en` and `bn` are shown to the person fixing the file."""

    def __init__(self, column: str, code: str, en: str, bn: str) -> None:
        super().__init__(en)
        self.column, self.code, self.en, self.bn = column, code, en, bn


class RowError(Exception):
    """A row cannot be imported; carries every problem found in it."""

    def __init__(self, problems: list[CellError]) -> None:
        super().__init__("; ".join(p.en for p in problems))
        self.problems = problems


def canon(column: Column, raw: str) -> str:
    """The one spelling of a cell. A cell and the exported value of the same data have the same canon, which is what
    makes an unchanged row recognisable and an export → import round trip a no-op."""
    text = (raw or "").strip()
    if not text:
        return ""
    kind = column.kind
    if kind == "bool":
        low = text.lower()
        if low in BOOL_TRUE:
            return "yes"
        if low in BOOL_FALSE:
            return "no"
        raise CellError(column.key, "invalid_bool", "Use yes or no.", "হ্যাঁ বা না লিখুন।")
    if kind == "int":
        try:
            whole: Decimal | None = Decimal(text)
        except InvalidOperation:
            whole = None
        if whole is None or whole != whole.to_integral_value():
            raise CellError(column.key, "invalid_number", "Enter a whole number.", "পূর্ণসংখ্যা দিন।")
        return str(int(whole))
    if kind == "decimal":
        try:
            value = Decimal(text)
        except InvalidOperation:
            raise CellError(column.key, "invalid_number", "Enter a number.", "একটি সংখ্যা দিন।") from None
        if not value.is_finite():
            raise CellError(column.key, "invalid_number", "Enter a number.", "একটি সংখ্যা দিন।")
        return format(value.normalize(), "f")
    if kind == "code":
        return text.upper()
    if kind in ("path", "ref"):  # codes (or category paths, from the top: ELECTRICAL/CABLES) are capital letters
        return "/".join(part.strip().upper() for part in text.split("/") if part.strip())
    if kind == "date":
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            raise CellError(
                column.key, "invalid_date", "Enter a date as YYYY-MM-DD.", "তারিখ YYYY-MM-DD আকারে দিন।"
            ) from None
    if kind == "enum":
        choice = text.upper().replace(" ", "_")
        if choice not in column.choices:
            raise CellError(
                column.key,
                "not_a_choice",
                f"Choose one of: {', '.join(column.choices)}.",
                f"এগুলোর একটি বেছে নিন: {', '.join(column.choices)}।",
            )
        return choice
    if kind == "multi":
        return MULTI_SEPARATOR.join(part.strip() for part in text.split(MULTI_SEPARATOR) if part.strip())
    return text


@dataclass
class Plan:
    action: str  # CREATE, UPDATE, UNCHANGED
    key: tuple[str, ...]
    existing: Any = None
    values: dict[str, str] = field(default_factory=dict)  # canonical cells of the row, by column key
    changed: tuple[str, ...] = ()  # for UPDATE: the columns that differ


class Context:
    """Lookups of the organization's records for one run: code → id maps, reverse maps for export, and whatever else
    the entity needs. A record created by an earlier row is added with `add`, so a later row can refer to it."""

    def __init__(self, organization: Organization) -> None:
        self.organization = organization
        self.forward: dict[str, dict[str, uuid.UUID]] = {}
        self.reverse: dict[str, dict[uuid.UUID, str]] = {}
        self.extra: dict[str, Any] = {}

    def load(self, name: str, pairs: Iterable[tuple[str, uuid.UUID]]) -> None:
        forward = self.forward[name] = {}
        reverse = self.reverse[name] = {}
        for code, pk in pairs:
            forward[code] = pk
            reverse[pk] = code

    def add(self, name: str, code: str, pk: uuid.UUID) -> None:
        self.forward.setdefault(name, {})[code] = pk
        self.reverse.setdefault(name, {})[pk] = code

    def find(self, name: str, code: str, column: str) -> uuid.UUID:
        pk = self.forward.get(name, {}).get(code)
        if pk is None:
            raise CellError(column, "not_found", f"{code} was not found.", f"{code} পাওয়া যায়নি।")
        return pk

    def code_of(self, name: str, pk: uuid.UUID | None) -> str:
        return self.reverse.get(name, {}).get(pk, "") if pk else ""


class Entity:
    """Subclasses fill in the columns and four hooks: `key_of`, `find_existing`, `export_row`, `create`/`change`."""

    key = ""
    label_en = ""
    label_bn = ""
    import_permissions: tuple[str, ...] = ()
    export_permission = "masterdata.item.view"
    allows_activation = True  # an `is_active` column
    immutable: tuple[str, ...] = ()  # key columns: a different or blank cell is never a change
    keep_blank: tuple[str, ...] = ()  # a blank cell here means "leave as it is", not "clear it"
    batch = False  # True: rows are collected by `create` and written together by `finish`
    can_export = True

    # ---- shape
    def columns(self, organization: Organization) -> list[Column]:
        raise NotImplementedError

    def lists(self, organization: Organization) -> dict[str, list[str]]:
        """Allowed values to offer in the sheet, by `Column.list_name`."""
        return {}

    def order(self, rows: list[dict[str, str]]) -> list[int]:
        """The order rows are carried out in (indexes into `rows`). Default: as in the file."""
        return list(range(len(rows)))

    # ---- one run
    def begin(self, organization: Organization) -> Context:
        return Context(organization)

    def prepare(self, ctx: Context, rows: list[dict[str, str]]) -> None:
        """Called once, after `begin` and before the first row, with every row of the file. An entity whose rows lock
        shared records for the whole run (all in one transaction) takes those locks here, in one fixed order."""

    def key_of(self, ctx: Context, values: dict[str, str]) -> tuple[str, ...]:
        raise NotImplementedError

    def find_existing(self, ctx: Context, key: tuple[str, ...], values: dict[str, str]) -> Any:
        raise NotImplementedError

    def export_row(self, ctx: Context, obj: Any) -> dict[str, str]:
        raise NotImplementedError

    def check_row(self, ctx: Context, values: dict[str, str], existing: Any) -> None:
        """Rules that need more than one cell; raise CellError."""

    def create(self, ctx: Context, actor: User, values: dict[str, str]) -> Any:
        raise NotImplementedError

    def change(self, ctx: Context, actor: User, obj: Any, values: dict[str, str], changed: tuple[str, ...]) -> Any:
        raise NotImplementedError

    def set_active(self, actor: User, obj: Any, active: bool) -> Any:
        raise NotImplementedError

    def after_create(self, ctx: Context, obj: Any, values: dict[str, str]) -> None:
        """Let later rows find the new record."""

    # ---- the whole export
    def finish(self, ctx: Context, actor: User, job_key: uuid.UUID) -> Iterable[BatchResult]:
        """A batch entity writes what `create` collected: (row numbers, record id, or the error that refused them)."""
        return ()

    def check_commit(self, organization: Organization, earlier_records: Iterable[uuid.UUID]) -> None:
        """A batch entity refuses a file whose earlier import (these records) must not be repeated."""

    def export_objects(self, organization: Organization, ctx: Context) -> Iterator[Any]:
        raise NotImplementedError

    def export_rows(self, organization: Organization) -> Iterator[dict[str, str]]:
        ctx = self.begin(organization)
        for obj in self.export_objects(organization, ctx):
            yield self.export_row(ctx, obj)

    # ---- planning
    def plan(self, ctx: Context, raw: dict[str, str], columns: list[Column]) -> Plan:
        problems: list[CellError] = []
        values: dict[str, str] = {}
        by_key = {c.key: c for c in columns}
        for key, cell in raw.items():
            column = by_key.get(key)
            if column is None:
                continue
            try:
                values[key] = canon(column, cell)
            except CellError as error:
                problems.append(error)
            if column.required and key in values and not values[key]:
                problems.append(CellError(key, "required", "This cell is required.", "এই ঘরটি আবশ্যক।"))
        for column in columns:  # a code that does not exist is reported together with the other cell problems
            code = values.get(column.key, "")
            if column.kind == "ref" and code and not any(p.column == column.key for p in problems):
                try:
                    ctx.find(column.ref, code, column.key)
                except CellError as error:
                    problems.append(error)
        if problems:
            raise RowError(problems)
        try:
            row_key = self.key_of(ctx, values)
            existing = self.find_existing(ctx, row_key, values)
            self.check_row(ctx, values, existing)
        except CellError as error:
            raise RowError([error]) from None
        if existing is None:
            return Plan("CREATE", row_key, None, values)
        current = self.export_row(ctx, existing)
        changed = tuple(
            k
            for k, v in values.items()
            if k not in self.immutable and v != current.get(k, "") and (v or k not in self.keep_blank)
        )
        return Plan("UPDATE" if changed else "UNCHANGED", row_key, existing, values, changed)
