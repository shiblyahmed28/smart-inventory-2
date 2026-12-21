"""The Requisition & Issue Note: one bilingual page to print. Every label is in both languages.
FUTURE(13.3): print templates an organization can edit replace this fixed layout."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from apps.masterdata import selectors as masterdata
from core.common.fonts import font_faces
from core.common.lengths import format_ft_in
from core.settings_registry import selectors as settings_selectors

from .models import Requisition

CSS = """
@page { size: A4; margin: 15mm; @bottom-right { content: counter(page) "/" counter(pages); font-size: 8pt } }
body { font-family: NoteLatin, NoteBangla, sans-serif; font-size: 9.5pt; color: #000 }
h1 { font-size: 13pt; margin: 0 } h2 { font-size: 11pt; margin: 2mm 0 4mm; font-weight: 400 }
table { width: 100%; border-collapse: collapse; margin-bottom: 5mm }
th, td { border: 0.3mm solid #000; padding: 1.2mm 2mm; text-align: left; vertical-align: top }
td.n, th.n { text-align: right }
table.facts td, table.facts th { border: none; padding: 0.4mm 2mm 0.4mm 0 }
.signs { display: flex; gap: 8mm; margin-top: 18mm }
.signs div { flex: 1; border-top: 0.3mm solid #000; padding-top: 1mm }
"""


def _number(value: object) -> str:
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _quantity(value: Decimal, unit: Any) -> str:
    return format_ft_in(value) if unit and unit.display_format == "ft-in" else _number(value)


def _day(value: object) -> str:
    return timezone.localtime(value).strftime("%d/%m/%Y %H:%M") if value else ""  # type: ignore[arg-type]


def html(requisition: Requisition) -> str:
    organization = requisition.organization
    shown = settings_selectors.number_display(organization)
    lines = requisition.lines.select_related("item__base_uom").order_by("line_no")
    units = {x.pk: x for x in masterdata.uoms(organization)}
    facts = (
        ("Number / নম্বর", shown(requisition.number)),
        ("State / অবস্থা", requisition.get_state_display()),
        ("Requester / অনুরোধকারী", requisition.requester.display_name),
        ("Unit / দপ্তর", requisition.org_unit.name_en if requisition.org_unit else ""),
        ("Store / গুদাম", f"{requisition.warehouse.code} — {requisition.warehouse.name_en}"),
        ("Submitted / জমা", _day(requisition.submitted_at)),
        ("Purpose / উদ্দেশ্য", requisition.purpose),
    )
    rows = format_html_join(
        "",
        "<tr><td class=n>{}</td><td>{}</td><td>{}<br>{}</td><td>{}</td>"
        "<td class=n>{}</td><td class=n>{}</td><td class=n>{}</td></tr>",
        (
            (
                x.line_no, x.item.code, x.item.name_en, x.item.name_bn, x.item.base_uom.code,
                *(
                    _quantity(q, units.get(x.item.base_uom_id))
                    for q in (x.base_qty, x.approved_base_qty, x.issued_base_qty)
                ),
            )
            for x in lines
        ),
    )  # fmt: skip
    issues = format_html_join(
        "",
        "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>",
        (
            (shown(x.transaction.number), _day(x.created_at), x.issued_by.display_name, _day(x.confirmed_at))
            for x in requisition.issues.filter(reversed_at__isnull=True).select_related("transaction", "issued_by")
        ),
    )
    return str(
        format_html(
            "<!doctype html><html lang=en><head><meta charset=utf-8><title>{}</title><style>{}</style></head><body>"
            "<h1>{}</h1><h2>Requisition &amp; Issue Note / রিকুইজিশন ও ইস্যু নোট</h2>"
            "<table class=facts>{}</table>"
            "<table><thead><tr><th>#</th><th>Code / কোড</th><th>Item / পণ্য</th><th>Unit / একক</th>"
            "<th class=n>Asked / চাহিদা</th><th class=n>Approved / অনুমোদিত</th><th class=n>Issued / ইস্যু</th></tr>"
            "</thead><tbody>{}</tbody></table>"
            "<table><thead><tr><th>Issue / ইস্যু নং</th><th>Time / সময়</th><th>Issued by / প্রদানকারী</th>"
            "<th>Received / বুঝে পেয়েছেন</th></tr></thead><tbody>{}</tbody></table>"
            "<div class=signs><div>Requester / অনুরোধকারী</div><div>Approver / অনুমোদনকারী</div>"
            "<div>Store / ভাণ্ডার</div></div></body></html>",
            shown(requisition.number),
            # the style sheet holds quotes that must not be escaped; it is ours, nothing a person typed
            mark_safe(font_faces("NoteLatin", "NoteBangla") + CSS),  # noqa: S308
            organization.name_en,
            format_html_join("", "<tr><th>{}</th><td>{}</td></tr>", facts),
            rows,
            issues,
        )
    )


def pdf(requisition: Requisition) -> bytes:
    from weasyprint import HTML  # loads Pango: only when a PDF is asked for

    return bytes(HTML(string=html(requisition)).write_pdf())
