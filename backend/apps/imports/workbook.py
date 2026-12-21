"""Reading and writing the Excel (and CSV) files of imports: templates, uploads, exports and error files (3.5).

Files carry text. A header cell is `English / বাংলা`; when a file is read any of the key, the English label, the Bangla
label or the full header is accepted. A row whose first cell starts with `#` is a comment (the template's example row).
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from core.common.exceptions import ValidationFailed

from .entities.base import Column

MAX_ROWS = 20_000
MAX_BYTES = 10 * 1024 * 1024
DATA_SHEET = "Data"
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(bold=True, color="FFFFFF")
EXAMPLE_FONT = Font(italic=True, color="7F7F7F")


class FileProblem(ValidationFailed):
    """The file as a whole cannot be used."""


def _problem(code: str, en: str, bn: str) -> FileProblem:
    return FileProblem(en, message_bn=bn, code=code, details=[{"field": "file", "code": code, "message": en}])


def cell_text(value: Any) -> str:
    """A cell as the text the entities canonicalise."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return format(Decimal(repr(value)).normalize(), "f")
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def _aliases(columns: list[Column]) -> dict[str, str]:
    found: dict[str, str] = {}
    for column in columns:
        for name in (column.key, column.en, column.bn, column.header):
            found.setdefault(name.strip().lower(), column.key)
    return found


def _iter_sheet_rows(content: bytes, file_name: str) -> Iterable[list[Any]]:
    if file_name.lower().endswith(".csv"):
        try:
            decoded = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise _problem(
                "not_utf8", "The CSV file must be saved as UTF-8.", "সিএসভি ফাইল UTF-8 হিসেবে সংরক্ষণ করতে হবে।"
            ) from None
        yield from csv.reader(io.StringIO(decoded))
        return
    try:
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise _problem(
            "not_a_workbook",
            "The file is not a readable Excel (.xlsx) or CSV file.",
            "ফাইলটি পড়া যায় এমন এক্সেল (.xlsx) বা সিএসভি ফাইল নয়।",
        ) from None
    sheet = book[DATA_SHEET] if DATA_SHEET in book.sheetnames else book.worksheets[0]
    for row in sheet.iter_rows(values_only=True):
        yield list(row)
    book.close()


def read_rows(
    content: bytes, file_name: str, columns: list[Column]
) -> tuple[list[str], list[str], list[tuple[int, dict[str, str]]]]:
    """(column keys in the file, unknown header texts, [(sheet row number, {key: text})]). Raises FileProblem."""
    if len(content) > MAX_BYTES:
        raise _problem(
            "file_too_big",
            f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.",
            f"ফাইলটি {MAX_BYTES // (1024 * 1024)} এমবির বেশি বড়।",
        )
    aliases = _aliases(columns)
    keys: list[str | None] = []
    unknown: list[str] = []
    rows: list[tuple[int, dict[str, str]]] = []
    header_seen = False
    for number, cells in enumerate(_iter_sheet_rows(content, file_name), start=1):
        if not header_seen:
            if not any(cell_text(c) for c in cells):
                continue  # blank rows above the header
            header_seen = True
            for cell in cells:
                header = cell_text(cell)
                key = aliases.get(header.lower()) if header else None
                if header and key is None:
                    unknown.append(header)
                keys.append(key)
            repeated = {k for k in keys if k and keys.count(k) > 1}
            if repeated:
                raise _problem(
                    "duplicate_columns",
                    f"Column(s) appear twice: {', '.join(sorted(repeated))}.",
                    f"কলাম দুইবার আছে: {', '.join(sorted(repeated))}।",
                )
            missing = [c for c in columns if c.required and c.key not in keys]
            if missing:
                names = ", ".join(c.en for c in missing)
                raise _problem(
                    "missing_columns",
                    f"Required column(s) are missing: {names}.",
                    f"আবশ্যক কলাম নেই: {', '.join(c.bn for c in missing)}।",
                )
            continue
        texts = [cell_text(c) for c in cells]
        if not any(texts) or texts[0].startswith("#"):
            continue
        rows.append((number, {key: texts[i] for i, key in enumerate(keys) if key and i < len(texts)}))
        if len(rows) > MAX_ROWS:
            raise _problem(
                "too_many_rows",
                f"A file can have at most {MAX_ROWS:,} rows. Split it.",
                f"একটি ফাইলে সর্বোচ্চ {MAX_ROWS:,} সারি থাকতে পারে। ভাগ করুন।",
            )
    if not header_seen:
        raise _problem("empty_file", "The file is empty.", "ফাইলটি খালি।")
    if not rows:
        raise _problem("no_rows", "The file has a header but no data rows.", "ফাইলে শিরোনাম আছে কিন্তু কোনো তথ্য নেই।")
    return [k for k in keys if k], unknown, rows


def _header_row(sheet: Any, columns: list[Column]) -> None:
    sheet.append([c.header for c in columns])
    for index, column in enumerate(columns, start=1):
        cell = sheet.cell(row=1, column=index)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        sheet.column_dimensions[get_column_letter(index)].width = max(14, min(36, len(column.header) + 4))
    sheet.freeze_panes = "A2"


def _bytes(book: Workbook) -> bytes:
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def build_template(columns: list[Column], lists: dict[str, list[str]], entity_en: str, entity_bn: str) -> bytes:
    """Header, a grey example row, the help sheet, and drop-down lists where a column has a fixed set of values."""
    book = Workbook()
    data = book.active
    assert data is not None
    data.title = DATA_SHEET
    _header_row(data, columns)
    example = [c.example for c in columns]
    if example and example[0] != "":
        example[0] = "#" + example[0]
    else:
        example = ["#", *example[1:]]
    data.append(example)
    for index in range(1, len(columns) + 1):
        data.cell(row=2, column=index).font = EXAMPLE_FONT

    help_sheet = book.create_sheet("Help")
    help_sheet.append(["Column", "কলাম", "Required / আবশ্যক", "Notes", "নোট", "Example / উদাহরণ"])
    for cell in help_sheet[1]:
        cell.font = Font(bold=True)
    for column in columns:
        help_sheet.append(
            [
                column.en,
                column.bn,
                "yes / হ্যাঁ" if column.required else "",
                column.help_en,
                column.help_bn,
                column.example,
            ]
        )
    help_sheet.append([])
    help_sheet.append([f"{entity_en} / {entity_bn}"])
    help_sheet.append(
        [
            "Rows starting with # are ignored, so the grey example row can stay.",
            "# দিয়ে শুরু হওয়া সারি বাদ যায়, তাই ধূসর উদাহরণ সারি রেখে দেওয়া যায়।",
        ]
    )
    help_sheet.append(
        [
            "Yes / no cells accept yes, no, true, false, 1, 0, হ্যাঁ, না.",
            "হ্যাঁ/না ঘরে yes, no, true, false, 1, 0, হ্যাঁ, না চলে।",
        ]
    )
    for width, letter in zip((26, 26, 18, 52, 52, 24), "ABCDEF", strict=True):
        help_sheet.column_dimensions[letter].width = width

    lists_sheet = book.create_sheet("Lists")
    placed: dict[str, str] = {}
    for position, (name, values) in enumerate(sorted(lists.items()), start=1):
        lists_sheet.cell(row=1, column=position, value=name)
        for row, value in enumerate(values, start=2):
            lists_sheet.cell(row=row, column=position, value=value)
        if values:
            letter = get_column_letter(position)
            placed[name] = f"=Lists!${letter}$2:${letter}${len(values) + 1}"
    lists_sheet.sheet_state = "hidden"
    for index, column in enumerate(columns, start=1):
        if column.kind == "bool":
            validation = DataValidation(type="list", formula1='"yes,no"', allow_blank=True)
        elif column.list_name in placed:
            validation = DataValidation(type="list", formula1=placed[column.list_name], allow_blank=True)
        else:
            continue
        validation.error = "Choose a value from the list. / তালিকা থেকে একটি মান বেছে নিন।"
        data.add_data_validation(validation)
        letter = get_column_letter(index)
        validation.add(f"{letter}3:{letter}{MAX_ROWS + 2}")
    return _bytes(book)


FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def _append(sheet: Any, values: list[Any]) -> None:
    """Add a row of data. Text that starts like a formula is kept as text (never a formula cell) and marked with a
    quote prefix, so Excel never runs it and reading the file back returns the same text."""
    sheet.append(values)
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str) and cell.value.startswith(FORMULA_STARTS):
            cell.data_type = "s"
            cell.quotePrefix = True


def build_export(columns: list[Column], rows: Iterable[dict[str, str]]) -> bytes:
    book = Workbook()
    data = book.active
    assert data is not None
    data.title = DATA_SHEET
    _header_row(data, columns)
    for row in rows:
        _append(data, [row.get(c.key, "") for c in columns])
    return _bytes(book)


def build_error_file(columns: list[Column], failed: list[tuple[int, dict[str, str], list[dict[str, str]]]]) -> bytes:
    """Sheet "Errors" lists every problem (row, column, message in English and Bangla); sheet "Data" has only the rows
    that failed, in the import format, so they can be fixed and sent again."""
    book = Workbook()
    errors = book.active
    assert errors is not None
    errors.title = "Errors"
    errors.append(["Row / সারি", "Column / কলাম", "Code", "Message (English)", "বার্তা (বাংলা)"])
    for cell in errors[1]:
        cell.font = Font(bold=True)
    by_key = {c.key: c for c in columns}
    for number, _data, problems in failed:
        for problem in problems:
            column = by_key.get(problem.get("column", ""))
            _append(
                errors,
                [
                    number,
                    column.header if column else problem.get("column", ""),
                    problem.get("code", ""),
                    problem.get("message_en", ""),
                    problem.get("message_bn", ""),
                ],
            )
    for width, letter in zip((10, 30, 18, 70, 70), "ABCDE", strict=True):
        errors.column_dimensions[letter].width = width
    data = book.create_sheet(DATA_SHEET)
    _header_row(data, columns)
    for _number, row, _problems in failed:
        _append(data, [row.get(c.key, "") for c in columns])
    return _bytes(book)
