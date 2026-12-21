"""Setting definitions and module flags, declared in code (like permission codes). Each app has a `settings_defs.py`::

    from core.settings_registry.registry import Level, SettingDef, SettingType, register

    register(SettingDef("workflow.allow_self_approval", SettingType.BOOL, False,
                        "Allow approving your own request", "নিজের অনুরোধ নিজে অনুমোদন"))

Values are stored in `SettingValue` and read with `core.settings_registry.selectors.get`.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class Level(StrEnum):
    SYSTEM = "SYSTEM"
    ORGANIZATION = "ORGANIZATION"
    WAREHOUSE = "WAREHOUSE"
    ITEM = "ITEM"


class SettingType(StrEnum):
    BOOL = "bool"
    INT = "int"
    TEXT = "text"
    CHOICE = "choice"
    MULTI_CHOICE = "multi_choice"


KEY_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,2}$")  # module.name, or module.kind.name (9.1)


class InvalidValue(ValueError):
    """A value that does not fit its definition. Carries both languages."""

    def __init__(self, en: str, bn: str) -> None:
        super().__init__(en)
        self.en, self.bn = en, bn


@dataclass(frozen=True)
class SettingDef:
    key: str
    type: SettingType
    default: Any
    name_en: str
    name_bn: str
    levels: frozenset[Level] = frozenset({Level.SYSTEM, Level.ORGANIZATION})
    choices: tuple[str, ...] = ()
    minimum: int | None = None
    maximum: int | None = None
    secret: bool = False
    pattern: str = ""  # TEXT only: the whole value has to match
    help_en: str = ""
    help_bn: str = ""

    @property
    def module(self) -> str:
        return self.key.split(".", 1)[0]

    def clean(self, value: Any) -> Any:
        """`value` if it fits this definition, else `InvalidValue`."""
        kind = self.type
        if kind == SettingType.BOOL:
            if not isinstance(value, bool):
                raise InvalidValue("Choose true or false.", "সত্য অথবা মিথ্যা বেছে নিন।")
        elif kind == SettingType.INT:
            if not isinstance(value, int) or isinstance(value, bool):
                raise InvalidValue("Enter a whole number.", "একটি পূর্ণসংখ্যা দিন।")
            if (self.minimum is not None and value < self.minimum) or (
                self.maximum is not None and value > self.maximum
            ):
                raise InvalidValue(
                    f"Enter a number from {self.minimum} to {self.maximum}.",
                    f"{self.minimum} থেকে {self.maximum} এর মধ্যে একটি সংখ্যা দিন।",
                )
        elif kind == SettingType.TEXT:
            if not isinstance(value, str) or len(value) > 2000:
                raise InvalidValue("Enter text (up to 2000 characters).", "লেখা দিন (সর্বোচ্চ ২০০০ অক্ষর)।")
            if self.pattern and not re.fullmatch(self.pattern, value):
                raise InvalidValue(
                    "This text has characters that are not allowed.", "এই লেখায় অনুমোদিত নয় এমন অক্ষর আছে।"
                )
        elif kind == SettingType.CHOICE:
            if value not in self.choices:
                raise InvalidValue("Choose one of the listed values.", "তালিকার একটি মান বেছে নিন।")
        elif kind == SettingType.MULTI_CHOICE:
            if not isinstance(value, list) or not value or any(item not in self.choices for item in value):
                raise InvalidValue("Choose one or more of the listed values.", "তালিকার এক বা একাধিক মান বেছে নিন।")
            return sorted(set(value))
        return value


@dataclass(frozen=True)
class ModuleDef:
    key: str
    name_en: str
    name_bn: str
    default: bool = False  # off until the module is built and somebody turns it on


_settings: dict[str, SettingDef] = {}
_modules: dict[str, ModuleDef] = {}
_guards: dict[str, Callable[[uuid.UUID], None]] = {}


def register_guard(key: str, guard: Callable[[uuid.UUID], None]) -> None:
    """`guard(organization_id)` runs before the effective value of `key` changes in an organization; it raises to
    refuse the change (inside the caller's transaction)."""
    _guards[key] = guard


def guard_of(key: str) -> Callable[[uuid.UUID], None] | None:
    return _guards.get(key)


def register(*definitions: SettingDef) -> None:
    for definition in definitions:
        if not KEY_RE.match(definition.key):
            raise ValueError(f"Setting key {definition.key!r} must look like module.name or module.kind.name")
        existing = _settings.get(definition.key)
        if existing is not None and existing != definition:
            raise ValueError(f"Setting key {definition.key!r} is already registered differently")
        if definition.secret:
            if definition.type != SettingType.TEXT:
                raise ValueError(f"Secret setting {definition.key!r} must be of type text")
        else:
            definition.clean(definition.default)
        _settings[definition.key] = definition


def register_module(*modules: ModuleDef) -> None:
    for module in modules:
        existing = _modules.get(module.key)
        if existing is not None and existing != module:
            raise ValueError(f"Module flag {module.key!r} is already registered differently")
        _modules[module.key] = module


def definition(key: str) -> SettingDef:
    """The definition of `key`. An unknown key is a programming error: `KeyError`."""
    return _settings[key]


def definitions() -> list[SettingDef]:
    return sorted(_settings.values(), key=lambda d: d.key)


def is_registered(key: str) -> bool:
    return key in _settings


def module(key: str) -> ModuleDef:
    return _modules[key]


def modules() -> list[ModuleDef]:
    return sorted(_modules.values(), key=lambda m: m.key)


def is_module(key: str) -> bool:
    return key in _modules


def unregister(*keys: str) -> None:
    """Test helper."""
    for key in keys:
        _settings.pop(key, None)
        _modules.pop(key, None)
