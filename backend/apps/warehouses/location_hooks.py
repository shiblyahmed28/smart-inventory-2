"""Who has to hear about a new location, inside the transaction that makes it. The inventory app gives every location
its barcode (5.4); it depends on this app, so it registers itself at startup, like `stock_presence`."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from core.accounts.models import User

from .models import Location

Hook = Callable[[User | None, Iterable[Location]], None]


def _nothing(actor: User | None, locations: Iterable[Location]) -> None:
    return None


_hook: Hook = _nothing


def register(hook: Hook) -> None:
    global _hook
    _hook = hook


def created(actor: User | None, locations: Iterable[Location]) -> None:
    _hook(actor, locations)
