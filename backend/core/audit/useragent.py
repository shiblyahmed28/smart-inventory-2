"""Browser, operating system and device class from a User-Agent string. Deliberately small: enough for the login
history columns, no dependency. Unknown input gives empty strings, never an error."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class UserAgentInfo:
    browser: str = ""
    os: str = ""
    device: str = ""


# Order matters: Edge, Opera and Samsung Internet also say "Chrome", and Chrome also says "Safari".
_BROWSERS = (
    ("Edge", r"Edg(?:e|A|iOS)?/(\d+)"),
    ("Opera", r"(?:OPR|Opera)/(\d+)"),
    ("Samsung Internet", r"SamsungBrowser/(\d+)"),
    ("Firefox", r"(?:Firefox|FxiOS)/(\d+)"),
    ("Chrome", r"(?:HeadlessChrome|Chrome|CriOS)/(\d+)"),
    ("Safari", r"Version/(\d+)(?:[\d.]*) .*Safari/"),
)
# Android says "Linux", and iPhone/iPad say "like Mac OS X": the specific ones come first.
_SYSTEMS = (
    ("Android", r"Android"),
    ("iOS", r"iPhone|iPad|iPod"),
    ("Windows", r"Windows"),
    ("macOS", r"Mac OS X|Macintosh"),
    ("ChromeOS", r"CrOS"),
    ("Linux", r"Linux"),
)


def parse(value: str) -> UserAgentInfo:
    if not value:
        return UserAgentInfo()
    browser = ""
    for name, pattern in _BROWSERS:
        match = re.search(pattern, value)
        if match:
            browser = f"{name} {match.group(1)}"
            break
    system = next((name for name, pattern in _SYSTEMS if re.search(pattern, value)), "")
    if re.search(r"bot|crawler|spider", value, re.IGNORECASE):
        device = "bot"
    elif re.search(r"iPad|Tablet", value) or (system == "Android" and "Mobile" not in value):
        device = "tablet"
    elif re.search(r"Mobile|iPhone|iPod", value):
        device = "mobile"
    elif system:
        device = "desktop"
    else:
        device = ""
    return UserAgentInfo(browser=browser, os=system, device=device)
