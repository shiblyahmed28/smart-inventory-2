"""Reads of the settings registry. Business code reads a setting with::

    from core.settings_registry import selectors as settings_registry
    limit = settings_registry.get("files.max_upload_mb", org=organization)

Resolution: item -> warehouse -> organization -> system -> definition default. Non-secret values of an organization are
cached in Redis under a version that every change replaces; secret values are read from the database each time, so a
decrypted secret is never put into the cache.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from django.core.cache import cache
from django.db.models import Q, QuerySet

from core.organizations.models import Organization

from . import registry
from .models import FeatureFlag, NumberDigits, NumberSeries, SettingValue, TerminologyOverride
from .registry import Level

VERSION_KEY = "settings_registry:version"
CACHE_SECONDS = 300
DEFAULT = "DEFAULT"


@dataclass(frozen=True)
class Resolved:
    value: Any
    source: str  # a Level, or DEFAULT


def _id(value: Any) -> uuid.UUID | None:
    return getattr(value, "pk", value)


def bump_version() -> None:
    cache.set(VERSION_KEY, uuid.uuid4().hex, None)


def _version() -> str:
    version = cache.get(VERSION_KEY)
    if version is None:
        cache.add(VERSION_KEY, uuid.uuid4().hex, None)
        version = cache.get(VERSION_KEY)
    return str(version)


def _target(key: str, level: str, org: Any, warehouse: Any, item: Any) -> str:
    return f"{key}|{level}|{org or ''}|{warehouse or ''}|{item or ''}"


def _stored(org_id: uuid.UUID | None) -> dict[str, Any]:
    """Every non-secret value the organization can resolve (its own rows and the system rows), by target."""
    cache_key = f"settings_registry:values:{_version()}:{org_id or 'system'}"
    found: dict[str, Any] | None = cache.get(cache_key)
    if found is None:
        rows = SettingValue.objects.filter(
            Q(organization__isnull=True) | Q(organization_id=org_id), secret_value__isnull=True
        ).values_list("key", "level", "organization_id", "warehouse_id", "item_id", "value")
        found = {_target(key, level, o, w, i): value for key, level, o, w, i, value in rows}
        cache.set(cache_key, found, CACHE_SECONDS)
    return found


def _chain(
    definition: registry.SettingDef, org_id: Any, warehouse_id: Any, item_id: Any
) -> list[tuple[Level, Any, Any, Any]]:
    steps: list[tuple[Level, Any, Any, Any]] = []
    if org_id is not None and item_id is not None:
        steps.append((Level.ITEM, org_id, None, item_id))
    if org_id is not None and warehouse_id is not None:
        steps.append((Level.WAREHOUSE, org_id, warehouse_id, None))
    if org_id is not None:
        steps.append((Level.ORGANIZATION, org_id, None, None))
    steps.append((Level.SYSTEM, None, None, None))
    return [step for step in steps if step[0] in definition.levels]


def resolve(key: str, *, org: Any = None, warehouse: Any = None, item: Any = None) -> Resolved:
    """The effective value of `key` and the level it comes from."""
    definition = registry.definition(key)
    org_id = _id(org)
    chain = _chain(definition, org_id, _id(warehouse), _id(item))
    if definition.secret:
        for level, o, w, i in chain:
            row = SettingValue.objects.filter(
                key=key, level=level, organization_id=o, warehouse_id=w, item_id=i
            ).first()
            if row is not None and row.secret_value is not None:
                return Resolved(row.secret_value, level.value)
        return Resolved(definition.default, DEFAULT)
    stored = _stored(org_id)
    for level, o, w, i in chain:
        target = _target(key, level, o, w, i)
        if target in stored:
            return Resolved(stored[target], level.value)
    return Resolved(definition.default, DEFAULT)


def get(key: str, *, org: Any = None, warehouse: Any = None, item: Any = None) -> Any:
    return resolve(key, org=org, warehouse=warehouse, item=item).value


def describe(definition: registry.SettingDef, organization: Organization) -> dict[str, Any]:
    """One row of `GET /settings/`. A secret's value is never part of it."""
    if definition.secret:
        chain = _chain(definition, organization.pk, None, None)
        source = DEFAULT
        for level, o, w, i in chain:
            exists = SettingValue.objects.filter(
                key=definition.key, level=level, organization_id=o, warehouse_id=w, item_id=i,
                secret_value__isnull=False,
            ).exists()  # fmt: skip
            if exists:
                source = level.value
                break
        value, default, has_value = None, None, source != DEFAULT
    else:
        resolved = resolve(definition.key, org=organization)
        value, source, default, has_value = resolved.value, resolved.source, definition.default, True
    return {
        "key": definition.key,
        "module": definition.module,
        "type": definition.type.value,
        "name_en": definition.name_en,
        "name_bn": definition.name_bn,
        "help_en": definition.help_en,
        "help_bn": definition.help_bn,
        "levels": sorted(level.value for level in definition.levels),
        "choices": list(definition.choices),
        "minimum": definition.minimum,
        "maximum": definition.maximum,
        "is_secret": definition.secret,
        "has_value": has_value,
        "value": value,
        "default": default,
        "source": source,
    }


# ---------------------------------------------------------------- module flags
def module_state(key: str, organization: Any) -> Resolved:
    module = registry.module(key)
    rows = {
        row.organization_id: row.enabled
        for row in FeatureFlag.objects.filter(
            Q(organization__isnull=True) | Q(organization_id=_id(organization)), key=key
        )
    }
    if _id(organization) in rows and _id(organization) is not None:
        return Resolved(rows[_id(organization)], Level.ORGANIZATION.value)
    if None in rows:
        return Resolved(rows[None], Level.SYSTEM.value)
    return Resolved(module.default, DEFAULT)


def module_enabled(key: str, organization: Any) -> bool:
    return bool(module_state(key, organization).value)


def describe_module(key: str, organization: Organization) -> dict[str, Any]:
    module = registry.module(key)
    state = module_state(key, organization)
    return {
        "key": key,
        "name_en": module.name_en,
        "name_bn": module.name_bn,
        "enabled": state.value,
        "source": state.source,
    }


# ---------------------------------------------------------------- organization-owned rows
def terminology(organization: Organization) -> QuerySet[TerminologyOverride]:
    return TerminologyOverride.objects.for_org(organization).filter(is_active=True)


def number_series(organization: Organization) -> QuerySet[NumberSeries]:
    return NumberSeries.objects.for_org(organization).select_related("fiscal_year")


# ---------------------------------------------------------------- how document numbers are shown
_TWO = r"\d{2}"
_TOKEN_SHAPES = {"FY": r"\d{4}-\d{2}", "YYYY": r"\d{4}", "YY": _TWO, "MM": _TWO, "DD": _TWO, "WH": "[A-Z0-9._-]+"}
_BANGLA_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def _shape(pattern: str, prefix: str) -> str:
    """A regular expression (read by Python and the browser) for the numbers a pattern makes."""
    parts = []
    for index, piece in enumerate(re.split(r"\{([A-Z]+(?::\d+)?|#+)\}", pattern)):
        if index % 2 == 0:
            parts.append(re.escape(piece))
        elif piece == "PREFIX":
            parts.append(re.escape(prefix))
        elif piece in _TOKEN_SHAPES:
            parts.append(_TOKEN_SHAPES[piece])
        else:
            width = len(piece) if piece.startswith("#") else int(piece.split(":")[1])
            parts.append(rf"\d{{{width},}}")
    return f"^{''.join(parts)}$"


def bangla_number_shapes(organization: Organization) -> list[str]:
    """The numbers this organization shows with Bangla digits. Numbers are stored with Latin digits."""
    rows = NumberSeries.objects.for_org(organization).filter(digits=NumberDigits.BANGLA)
    return sorted({_shape(pattern, prefix) for pattern, prefix in rows.values_list("pattern", "prefix")})


def number_display(organization: Organization) -> Callable[[str], str]:
    """For printed documents: a number as its series says to show it."""
    shapes = [re.compile(x, re.ASCII) for x in bangla_number_shapes(organization)]

    def shown(number: str) -> str:
        return number.translate(_BANGLA_DIGITS) if any(x.match(number) for x in shapes) else number

    return shown
