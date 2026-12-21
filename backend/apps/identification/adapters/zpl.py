"""Labels as ZPL II for 203 dpi printers. Text is sent as UTF-8 (^CI28); Bangla prints only on a printer that has a
Bangla font loaded (TBD until a device is chosen), so a PDF is the safe choice for Bangla."""

from __future__ import annotations

from collections.abc import Sequence

from ..models import LabelLanguage, LabelTemplate, Symbology
from ..services.codes import printable_in_code128
from . import Label

DOTS_PER_MM = 8


def _field(text: str) -> str:
    """`^FH` data: the characters that would start a command are sent as hex."""
    safe = text.replace("_", "_5F").replace("^", "_5E").replace("~", "_7E")
    return f"^FH^FD{safe}^FS"


def _one(template: LabelTemplate, label: Label) -> str:
    width = int(float(template.width_mm) * DOTS_PER_MM)
    height = int(float(template.height_mm) * DOTS_PER_MM)
    font = max(18, min(30, height // 10))
    out = [f"^XA^CI28^PW{width}^LL{height}"]
    y = 8

    def text(value: str) -> None:
        nonlocal y
        out.append(f"^FO16,{y}^A0N,{font},{font}^FB{width - 32},1,0,C{_field(value)}")
        y += font + 4

    index = 1 if template.language == LabelLanguage.BN else 0
    if "name" in template.fields and "name" in label.text:
        text(label.text["name"][index])
    code_height = int(height * 0.4)
    bars = template.symbology in (Symbology.CODE128, Symbology.BOTH) and printable_in_code128(label.value)
    if bars:
        out.append(f"^FO24,{y}^BY2^BCN,{code_height},N,N,N,A{_field(label.value)}")
    if template.symbology in (Symbology.QR, Symbology.BOTH) or not bars:
        magnify = max(2, min(8, code_height // 30))
        x = width - 30 * magnify - 16 if bars else 24
        out.append(f"^FO{x},{y}^BQN,2,{magnify}{_field('MA,' + label.qr)}")
    y += code_height + 8
    for field in template.fields:
        if field != "name" and field in label.text:
            text(label.text[field][index])
    out.append("^XZ")
    return "".join(out)


def zpl(template: LabelTemplate, labels: Sequence[Label]) -> bytes:
    return ("\n".join(_one(template, label) for label in labels) + "\n").encode()
