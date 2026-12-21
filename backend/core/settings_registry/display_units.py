"""Unit codes shown as feet-inches. The units belong to a business app, which registers where to find them."""

from __future__ import annotations

from collections.abc import Callable

from core.organizations.models import Organization

_sources: list[Callable[[Organization], list[str]]] = []


def register(source: Callable[[Organization], list[str]]) -> None:
    if source not in _sources:
        _sources.append(source)


def ft_in_units(organization: Organization) -> list[str]:
    return sorted({code for source in _sources for code in source(organization)})
