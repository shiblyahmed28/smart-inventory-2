"""Feet and inches for units shown as `ft-in`. The stored quantity is always decimal feet; this only reads and writes
text. Mirrored by `frontend/src/i18n/lengths.ts`."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

_PLACES = Decimal("0.000001")  # the scale of a stored quantity
_INCH = Decimal("0.001")
_NUMBER = r"\d+(?:\.\d+)?"
_FEET_INCHES = re.compile(rf"^(-)?(\d+)\s*(?:['\u2032]\s*-?|-)\s*({_NUMBER})\s*(?:\"|\u2033)?$")
_FEET = re.compile(rf"^(-)?({_NUMBER})\s*['\u2032]?$")
_INCHES = re.compile(rf"^(-)?({_NUMBER})\s*(?:\"|\u2033)$")
_LATIN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def parse_ft_in(text: str) -> Decimal | None:
    """`712'-6"`, `712-6`, `712.5`, `712'` or `6"` as decimal feet; None when it is not a length."""
    given = text.strip().translate(_LATIN)
    if found := _FEET_INCHES.match(given):
        sign, feet, inches = found.group(1), Decimal(found.group(2)), Decimal(found.group(3))
        if inches >= 12:
            return None
    elif found := _FEET.match(given):
        sign, feet, inches = found.group(1), Decimal(found.group(2)), Decimal(0)
    elif found := _INCHES.match(given):
        sign, feet, inches = found.group(1), Decimal(0), Decimal(found.group(2))
    else:
        return None
    value = (feet + inches / 12).quantize(_PLACES, rounding=ROUND_HALF_UP)
    return -value if sign else value


def format_ft_in(value: Decimal) -> str:
    """712.5 → feet, inches. Inches are shown to three places, which hides the rounding of the stored feet."""
    size = abs(value)
    feet = int(size)
    inches = ((size - feet) * 12).quantize(_INCH, rounding=ROUND_HALF_UP)
    if inches >= 12:
        feet, inches = feet + 1, inches - 12
    shown = f"{inches:f}".rstrip("0").rstrip(".")
    sign = "-" if value < 0 and (feet or inches) else ""
    return f"{sign}{feet}\u2032-{shown or '0'}\u2033"
