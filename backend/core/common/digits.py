"""Bengali digits for documents made on the server."""

from __future__ import annotations

_BANGLA = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def bangla_digits(text: str) -> str:
    return text.translate(_BANGLA)
