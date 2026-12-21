"""WCAG contrast helpers (organization brand colour); mirrored in `frontend/src/theme/contrast.ts`."""

from __future__ import annotations

import re

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
MIN_BRAND_CONTRAST = 4.5  # against white (docs/mockup/README.md)


def normalize_hex(value: str) -> str | None:
    """`#abc` / `#AABBCC` -> `#AABBCC`; None if it is not a hex colour."""
    value = value.strip()
    if not _HEX.match(value):
        return None
    digits = value[1:]
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    return "#" + digits.upper()


def _luminance(hex_colour: str) -> float:
    def channel(i: int) -> float:
        c = int(hex_colour[1 + 2 * i : 3 + 2 * i], 16) / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(0) + 0.7152 * channel(1) + 0.0722 * channel(2)


def contrast_ratio(foreground: str, background: str = "#FFFFFF") -> float:
    a, b = sorted(
        (_luminance(normalize_hex(foreground) or "#000000"), _luminance(normalize_hex(background) or "#FFFFFF"))
    )
    return (b + 0.05) / (a + 0.05)
