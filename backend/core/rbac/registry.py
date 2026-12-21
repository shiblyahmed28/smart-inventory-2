"""The permission registry. Permissions are defined in code, one `permissions.py` per app::

    from core.rbac.registry import PermissionDef, register

    register("masterdata", PermissionDef("masterdata.item.view", "View items", "পণ্য দেখা", alias="ITEM_VIEW"))

`python manage.py sync_permissions` (also run by `seed_demo`) copies the registry into the `rbac_permission` table.
Codes are `module.resource.action`; a code that disappears from the code is deactivated, never deleted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CODE_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class PermissionDef:
    code: str
    name_en: str
    name_bn: str
    sensitive: bool = False  # highlighted in the role editor; grants are notified to admins
    alias: str = ""  # the name used in docs/CONCEPT.md, e.g. STOCK_IN
    description: str = ""


_registry: dict[str, tuple[str, PermissionDef]] = {}


def register(module: str, *definitions: PermissionDef) -> None:
    """Register permissions of `module`. The same definition twice is fine; a clash is a programming error."""
    for definition in definitions:
        if not CODE_RE.match(definition.code):
            raise ValueError(f"Permission code {definition.code!r} must look like module.resource.action")
        existing = _registry.get(definition.code)
        if existing and existing != (module, definition):
            raise ValueError(f"Permission code {definition.code!r} is already registered differently")
        _registry[definition.code] = (module, definition)


def definitions() -> list[tuple[str, PermissionDef]]:
    """(module, definition) for every registered permission, sorted by code."""
    return sorted(_registry.values(), key=lambda item: item[1].code)


def codes() -> frozenset[str]:
    return frozenset(_registry)


def is_registered(code: str) -> bool:
    return code in _registry
