"""XLSX, CSV and PDF of one report. All three take the same header and the same rows, already cut to the chosen
columns (`services.reports`), so a column that was not chosen cannot reach a file."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from html import escape
from typing import Any

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from core.common.digits import bangla_digits
from core.common.fonts import font_faces
from core.common.lengths import format_ft_in

from .base import DATE, DATETIME, MONEY, NUMBER, QUANTITY, Column

FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
NUMERIC = (QUANTITY, MONEY, NUMBER)
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")


@dataclass
class Section:
    """A warehouse's rows in the separate report; the whole report when combined."""

    title: str
    rows: list[list[Any]] = field(default_factory=list)
    totals: list[Any] | None = None


@dataclass
class Document:
    language: str
    title: str
    organization: str
    address: str
    logo: str  # a data URI, or nothing
    summary: list[tuple[str, str]]  # what was asked: warehouses, filters, mode, when, by whom
    columns: list[Column]
    sections: list[Section]
    totals: list[Any] | None  # over every section
    ft_in: frozenset[str] = frozenset()  # unit codes written as feet-inches in rows that carry their unit


def labels(language: str) -> dict[str, str]:
    if language == "bn":
        return {"total": "মোট", "grand": "সর্বমোট", "page": "পৃষ্ঠা", "none": "কোনো তথ্য নেই"}
    return {"total": "Total", "grand": "Grand total", "page": "Page", "none": "Nothing to show"}


def plain(value: Any, kind: str) -> str:
    """A cell as text: money with two places, quantities without trailing zeros."""
    if value is None:
        return ""
    if isinstance(value, str):  # a label in a column of numbers or dates ("Grand total")
        return value
    if kind == MONEY:
        return f"{Decimal(value):.2f}"
    if kind == QUANTITY:
        text = f"{Decimal(value):f}"
        return text.rstrip("0").rstrip(".") if "." in text else text
    if kind == DATETIME:
        return timezone.localtime(value).strftime("%d-%m-%Y %H:%M")
    if kind == DATE:
        return value.strftime("%d-%m-%Y")
    return str(value)


def _in_feet(document: Document, cells: Sequence[Any]) -> bool:
    """Whether this row's quantities are lengths shown as feet-inches. Totals mix units, so they stay decimal."""
    return any(c.key == "unit" and v in document.ft_in for c, v in zip(document.columns, cells, strict=True))


def _has_feet(document: Document) -> bool:
    return bool(document.ft_in) and any(
        kind == "row" and _in_feet(document, cells) for kind, cells in _every_row(document)
    )


def _safe(text: str) -> str:
    return f"'{text}" if text.startswith(FORMULA_STARTS) else text


def _total_row(columns: Sequence[Column], totals: list[Any], label: str) -> list[Any]:
    row = list(totals)
    for n, column in enumerate(columns):
        if not column.total:
            row[n] = label
            break
    return row


def _every_row(document: Document) -> Iterable[tuple[str, list[Any]]]:
    """(kind, cells) in order: "section", "row", "total"."""
    words = labels(document.language)
    for section in document.sections:
        if section.title:
            yield "section", [section.title]
        for row in section.rows:
            yield "row", row
        if section.totals is not None and section.title:
            yield "total", _total_row(document.columns, section.totals, words["total"])
    if document.totals is not None:
        yield "total", _total_row(document.columns, document.totals, words["grand"])


def to_csv(document: Document) -> bytes:
    """UTF-8 with a byte order mark, so that Excel reads Bangla."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([column.title(document.language) for column in document.columns])
    for kind, cells in _every_row(document):
        if kind == "section":
            writer.writerow([_safe(cells[0])])
            continue
        writer.writerow(
            [
                (
                    plain(value, column.type)
                    if column.type in NUMERIC and not isinstance(value, str)
                    else _safe(plain(value, column.type))
                )
                for column, value in zip(document.columns, cells, strict=True)
            ]
        )
    return out.getvalue().encode("utf-8-sig")


def to_xlsx(document: Document) -> bytes:
    book = Workbook(write_only=True)
    sheet = book.create_sheet("Report")
    twins = _has_feet(document)
    widths = [
        34 if c.bilingual else 18 for c in document.columns for _ in range(2 if twins and c.type == QUANTITY else 1)
    ]
    for n, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(n)].width = width

    def cell(value: Any, *, kind: str = "text", bold: bool = False, head: bool = False) -> WriteOnlyCell:
        numeric = kind in NUMERIC and value is not None and not isinstance(value, str)
        made = WriteOnlyCell(sheet, value=Decimal(value) if numeric else ("" if value is None else str(value)))
        if numeric:
            made.number_format = "#,##0.00" if kind == MONEY else "#,##0.######"
        else:
            made.value = "" if value is None else plain(value, kind)
            made.data_type = "s"  # text stays text, whatever it starts with: never a formula
        if head:
            made.fill, made.font = HEADER_FILL, Font(bold=True, color="FFFFFF")
            made.alignment = Alignment(vertical="center", wrap_text=True)
        elif bold:
            made.font = Font(bold=True)
        return made

    sheet.append([cell(document.organization, bold=True)])
    sheet.append([cell(document.title, bold=True)])
    for name, value in document.summary:
        sheet.append([cell(name), cell(value)])
    sheet.append([])
    heads: list[WriteOnlyCell] = []
    for column in document.columns:
        heads.append(cell(column.title(document.language), head=True))
        if twins and column.type == QUANTITY:
            heads.append(cell(f"{column.title(document.language)} (ft-in)", head=True))
    sheet.append(heads)
    for kind, cells in _every_row(document):
        if kind == "section":
            sheet.append([cell(cells[0], bold=True)])
            continue
        feet = kind == "row" and _in_feet(document, cells)
        made = []
        for column, value in zip(document.columns, cells, strict=True):
            made.append(cell(value, kind=column.type, bold=kind == "total"))
            if twins and column.type == QUANTITY:
                made.append(cell(_shown(value, column, document.language, feet=True) if feet else ""))
        sheet.append(made)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _shown(value: Any, column: Column, language: str, *, feet: bool = False) -> str:
    if feet and column.type == QUANTITY and value is not None and not isinstance(value, str):
        text = format_ft_in(Decimal(value))
        return bangla_digits(text) if language == "bn" else text
    text = plain(value, column.type)
    if column.type in NUMERIC and text and not isinstance(value, str):
        whole, _, rest = text.partition(".")
        sign, whole = ("-", whole[1:]) if whole.startswith("-") else ("", whole)
        grouped = f"{int(whole):,}"
        text = sign + grouped + (f".{rest}" if rest else "")
    return bangla_digits(text) if language == "bn" and column.type in (*NUMERIC, DATE, DATETIME) else text


def html(document: Document) -> str:
    language, words = document.language, labels(document.language)
    width = len(document.columns)
    number = "counter(page, bengali)" if language == "bn" else "counter(page)"
    pages = "counter(pages, bengali)" if language == "bn" else "counter(pages)"
    landscape = " landscape" if width > 5 else ""
    body = []
    for kind, cells in _every_row(document):
        if kind == "section":
            body.append(f'<tr class="section"><td colspan="{width}">{escape(cells[0])}</td></tr>')
            continue
        feet = kind == "row" and _in_feet(document, cells)
        tds = "".join(
            f'<td class="{"num" if c.type in NUMERIC else "txt"}">{escape(_shown(v, c, language, feet=feet))}</td>'
            for c, v in zip(document.columns, cells, strict=True)
        )
        body.append(f'<tr class="{kind}">{tds}</tr>')
    if not body:
        body.append(f'<tr><td colspan="{width}">{words["none"]}</td></tr>')
    heads = "".join(
        f'<th class="{"num" if c.type in NUMERIC else "txt"}">{escape(c.title(language))}</th>'
        for c in document.columns
    )
    summary = "".join(f"<div><b>{escape(n)}:</b> {escape(v)}</div>" for n, v in document.summary)
    logo = f'<img src="{document.logo}" alt="">' if document.logo else ""
    return (
        f'<!doctype html><html lang="{language}"><head><meta charset="utf-8"><style>'
        f"{font_faces('ReportLatin', 'ReportBangla')}"
        f"@page{{size:A4{landscape};margin:12mm 10mm 14mm;"
        f'@bottom-right{{content:"{words["page"]} " {number} " / " {pages};font:8pt ReportLatin,ReportBangla}}}}'
        "body{margin:0;font-family:ReportLatin,ReportBangla;font-size:8.5pt;color:#000}"
        "header{display:flex;gap:4mm;align-items:center;margin-bottom:2mm}header img{max-height:14mm;max-width:40mm}"
        "h1{font-size:13pt;margin:0}h2{font-size:11pt;margin:2mm 0}.summary{margin-bottom:3mm}"
        "table{width:100%;border-collapse:collapse}thead{display:table-header-group}"
        "th,td{border:0.3pt solid #999;padding:1mm 1.5mm;vertical-align:top;overflow-wrap:anywhere}"
        "th{background:#1f4e79;color:#fff;text-align:left}.num{text-align:right}"
        "tr{break-inside:avoid}.section td{background:#eef2f6;font-weight:700}.total td{font-weight:700}"
        "</style></head><body>"
        f"<header>{logo}<div><h1>{escape(document.organization)}</h1><div>{escape(document.address)}</div></div></header>"
        f'<h2>{escape(document.title)}</h2><div class="summary">{summary}</div>'
        f"<table><thead><tr>{heads}</tr></thead><tbody>{''.join(body)}</tbody></table></body></html>"
    )  # fmt: skip


def to_pdf(document: Document) -> bytes:
    from weasyprint import HTML  # loads Pango: only when a PDF is asked for

    return bytes(HTML(string=html(document)).write_pdf())
