"""The bundled fonts (Inter and Noto Sans Bengali) as `@font-face` rules with data URIs, for HTML and PDF made on the
server: nothing is fetched from anywhere (air-gapped installs)."""

from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

FONTS = Path(__file__).resolve().parent / "fonts"
FACES = (
    ("latin", "inter-latin-wght-normal.woff2", "100 900"),
    ("bangla", "noto-sans-bengali-bengali-400-normal.woff2", "400"),
    ("bangla", "noto-sans-bengali-bengali-700-normal.woff2", "700"),
)


@lru_cache(maxsize=4)
def font_faces(latin: str, bangla: str) -> str:
    """The rules, under the two family names the page uses."""
    families = {"latin": latin, "bangla": bangla}
    return "".join(
        f"@font-face{{font-family:{families[kind]};font-weight:{weight};"
        f"src:url(data:font/woff2;base64,{base64.b64encode((FONTS / name).read_bytes()).decode()}) format('woff2')}}"
        for kind, name, weight in FACES
    )
