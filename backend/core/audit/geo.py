"""Country and city of an IP address from a local GeoLite2 file, when the operator has put one in place
(`GEOIP_DB_PATH`). Never calls out: air-gapped installs simply get empty columns."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Protocol

import maxminddb
from django.conf import settings

logger = logging.getLogger(__name__)


class Lookup(Protocol):
    def __call__(self, ip: str | None) -> tuple[str | None, str | None]: ...


def _name(record: Any, key: str) -> str | None:
    value = ((record or {}).get(key) or {}).get("names", {}).get("en")
    return str(value)[:100] if value else None


def _nothing(ip: str | None) -> tuple[str | None, str | None]:
    return None, None


@contextmanager
def lookups() -> Iterator[Lookup]:
    """A `(ip) -> (country, city)` function, with the database file open for the duration of the block."""
    path = Path(settings.GEOIP_DB_PATH) if settings.GEOIP_DB_PATH else None
    if path is None or not path.is_file():
        yield _nothing
        return
    try:
        reader = maxminddb.open_database(str(path))
    except (OSError, maxminddb.InvalidDatabaseError):
        logger.warning("the GeoIP database cannot be read; login events get no location")
        yield _nothing
        return

    def find(ip: str | None) -> tuple[str | None, str | None]:
        if not ip:
            return None, None
        try:
            record = reader.get(ip)
        except ValueError:
            return None, None
        return _name(record, "country"), _name(record, "city")

    try:
        yield find
    finally:
        reader.close()
