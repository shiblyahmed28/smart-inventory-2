"""Code 128 and QR pictures, and the text inside a QR code. Pure functions: no database."""

from __future__ import annotations

import io

import barcode
import segno
from barcode.writer import ImageWriter, SVGWriter

QR_PREFIX = "SI"


def qr_payload(target_type: str, value: str) -> str:
    """`SI:<type>:<value>`: says it is ours and what it names; never anything about a person."""
    return f"{QR_PREFIX}:{target_type}:{value}"


def printable_in_code128(value: str) -> bool:
    return bool(value) and value.isascii() and value.isprintable()


def _code128(value: str, writer: SVGWriter | ImageWriter) -> bytes:
    out = io.BytesIO()
    # the text under the bars is written by the label itself, in a font of ours
    barcode.get("code128", value, writer=writer).write(out, options={"write_text": False, "quiet_zone": 2.5})
    return out.getvalue()


def code128_svg(value: str) -> bytes:
    return _code128(value, SVGWriter())


def code128_png(value: str) -> bytes:
    return _code128(value, ImageWriter())


def _qr(payload: str, kind: str) -> bytes:
    out = io.BytesIO()
    segno.make(payload, error="m", micro=False).save(out, kind=kind, border=4, scale=8)
    return out.getvalue()


def qr_svg(payload: str) -> bytes:
    return _qr(payload, "svg")


def qr_png(payload: str) -> bytes:
    return _qr(payload, "png")
