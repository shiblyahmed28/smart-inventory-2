"""Writes of the settings registry: setting values, module flags, terminology and number series. Every change is
audited in the same transaction. `next_number` is the only way a business number is taken."""

from __future__ import annotations

import re
import uuid
from datetime import date
from typing import Any

from django.core.exceptions import ImproperlyConfigured
from django.db import connection, transaction
from django.utils import timezone

from core.accounts.models import User
from core.audit import services as audit
from core.common.crypto import encrypt
from core.common.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ServiceUnavailable,
    UnprocessableError,
    ValidationFailed,
)
from core.organizations import selectors as org_selectors
from core.organizations import services as org_services
from core.organizations.models import FiscalYear, Organization
from core.rbac import selectors as rbac_selectors

from . import registry, selectors
from .models import FeatureFlag, NumberDigits, NumberReset, NumberSeries, SettingValue, TerminologyOverride
from .registry import Level

MANAGE = "settings.config.manage"


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def _guard_organization_wide(actor: User, organization: Organization) -> None:
    """Configuration belongs to the whole organization, so holding the permission for one unit is not enough."""
    if not rbac_selectors.effective_scope(actor, organization, MANAGE).everything:
        raise PermissionDeniedError(
            "Changing settings needs an organization-wide role.",
            message_bn="সেটিংস পরিবর্তনের জন্য পুরো প্রতিষ্ঠানব্যাপী ভূমিকা প্রয়োজন।",
            code="scope_too_narrow",
        )


def _guard_level(actor: User, organization: Organization, level: str) -> None:
    if level == Level.SYSTEM:
        if not actor.is_super_admin:
            raise PermissionDeniedError(
                "Only a super admin changes system-wide settings.",
                message_bn="শুধু সুপার অ্যাডমিন পুরো সিস্টেমের সেটিংস পরিবর্তন করতে পারেন।",
            )
    elif level == Level.ORGANIZATION:
        _guard_organization_wide(actor, organization)
    else:
        # FUTURE(3.2, 4.2): item and warehouse overrides through the API, once the row can be checked against
        # the organization and the caller's warehouse scope.
        raise _invalid(
            "level", "This level cannot be set yet.", "এই স্তরে এখনও সেট করা যায় না।", "level_not_available"
        )


def _changed() -> None:
    selectors.bump_version()
    transaction.on_commit(selectors.bump_version)


# ---------------------------------------------------------------- setting values
@transaction.atomic
def set_value(
    actor: User | None,
    key: str,
    value: Any,
    *,
    organization: Organization | None = None,
    warehouse_id: uuid.UUID | None = None,
    item_id: uuid.UUID | None = None,
) -> None:
    """Store `value` for `key` at the level the target arguments name (none: system). `value=None` removes the
    override, so the key resolves from the level above again. No permission check: see `change_setting`."""
    definition = registry.definition(key)
    if item_id is not None:
        level = Level.ITEM
    elif warehouse_id is not None:
        level = Level.WAREHOUSE
    elif organization is not None:
        level = Level.ORGANIZATION
    else:
        level = Level.SYSTEM
    if level not in definition.levels:
        raise _invalid("level", "This setting cannot be set at this level.", "এই স্তরে এই সেটিংটি সেট করা যায় না।")
    if level != Level.SYSTEM and organization is None:
        raise ValueError("a warehouse or item value needs its organization")

    guard = registry.guard_of(key)
    if guard is not None and organization is not None:
        now = selectors.get(key, org=organization)
        if (definition.default if value is None else value) != now:
            guard(organization.pk)

    target = {
        "key": key,
        "level": level.value,
        "organization_id": organization.pk if organization else None,
        "warehouse_id": warehouse_id,
        "item_id": item_id,
    }
    row = SettingValue.objects.select_for_update().filter(**target).defer("secret_value").first()

    def visible(raw: Any) -> Any:  # what the audit entry may show
        return audit_mask if definition.secret and raw is not None else raw

    audit_mask = "***"
    before = None
    if row is not None:
        before = audit_mask if definition.secret else row.value

    if value is None:
        if row is None:
            return
        audit.record(
            actor, "settings.value.cleared", row,
            {"key": key, "level": level.value, "before": before, "after": None},
        )  # fmt: skip
        SettingValue.objects.filter(pk=row.pk).delete()
        _changed()
        return

    try:
        value = definition.clean(value)
    except registry.InvalidValue as exc:
        raise _invalid("value", exc.en, exc.bn) from None
    if definition.secret:
        if not value:
            raise _invalid("value", "Enter the secret value.", "গোপন মানটি দিন।", "required")
        try:
            encrypt("probe")
        except ImproperlyConfigured:
            raise ServiceUnavailable(
                "Secrets cannot be stored: FIELD_ENCRYPTION_KEY is not configured on the server.",
                message_bn="গোপন মান সংরক্ষণ করা যাচ্ছে না: সার্ভারে FIELD_ENCRYPTION_KEY সেট করা নেই।",
            ) from None
        columns = {"value": None, "secret_value": value}
    else:
        columns = {"value": value, "secret_value": None}

    if row is None:
        row = SettingValue.objects.create(**target, **columns, created_by=actor, updated_by=actor)
    else:
        for name, column_value in columns.items():
            setattr(row, name, column_value)
        row.updated_by = actor
        row.save()
    audit.record(
        actor, "settings.value.changed", row,
        {"key": key, "level": level.value, "before": before, "after": visible(value)},
    )  # fmt: skip
    _changed()


def change_setting(actor: User, organization: Organization, key: str, level: str, value: Any) -> None:
    """`PUT /settings/{key}/`: who may set what, then `set_value`."""
    if not registry.is_registered(key):
        raise NotFoundError()
    _guard_level(actor, organization, level)
    set_value(actor, key, value, organization=organization if level == Level.ORGANIZATION else None)


# ---------------------------------------------------------------- module flags
@transaction.atomic
def change_module(actor: User, organization: Organization, key: str, level: str, enabled: bool | None) -> None:
    """Turn a module on or off at system or organization level; `enabled=None` removes the override."""
    if not registry.is_module(key):
        raise NotFoundError()
    _guard_level(actor, organization, level)
    owner = organization if level == Level.ORGANIZATION else None
    row = FeatureFlag.objects.select_for_update().filter(key=key, organization=owner).first()
    before = row.enabled if row else None
    if enabled is None:
        if row is None:
            return
        audit.record(actor, "settings.module.cleared", row, {"key": key, "before": before, "after": None})
        row.delete()
        return
    if row is None:
        row = FeatureFlag.objects.create(
            key=key, organization=owner, enabled=enabled, created_by=actor, updated_by=actor
        )
    else:
        row.enabled = enabled
        row.updated_by = actor
        row.save()
    audit.record(actor, "settings.module.changed", row, {"key": key, "before": before, "after": enabled})


# ---------------------------------------------------------------- terminology
TERM_FIELDS = ("key", "text_en", "text_bn", "is_active")
TERM_KEY_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")


def _check_texts(term: TerminologyOverride) -> None:
    if not term.text_en.strip() and not term.text_bn.strip():
        raise _invalid("text_en", "Enter the English or the Bangla text.", "ইংরেজি অথবা বাংলা লেখাটি দিন।", "required")


@transaction.atomic
def create_term(actor: User, organization: Organization, data: dict[str, Any]) -> TerminologyOverride:
    _guard_organization_wide(actor, organization)
    key = data["key"]
    if not TERM_KEY_RE.match(key):
        raise _invalid(
            "key",
            "The key may contain letters, digits, '.', ':', '_' and '-'.",
            "কী-তে শুধু অক্ষর, সংখ্যা, '.', ':', '_' ও '-' থাকতে পারে।",
        )
    term = TerminologyOverride.objects.for_org(organization).select_for_update().filter(key=key).first()
    if term is not None and term.is_active:
        raise ConflictError("This label is already overridden.", message_bn="এই লেবেলটি ইতিমধ্যে পরিবর্তন করা আছে।")
    before: dict[str, Any] = {}
    if term is None:
        term = TerminologyOverride(organization=organization, key=key, created_by=actor)
    else:  # it was removed earlier: bring the row back
        before = audit.snapshot(term, TERM_FIELDS)
        term.is_active, term.deactivated_at, term.deactivated_by = True, None, None
    term.text_en = data.get("text_en", "").strip()
    term.text_bn = data.get("text_bn", "").strip()
    term.updated_by = actor
    _check_texts(term)
    term.save()
    changes = audit.diff(before, audit.snapshot(term, TERM_FIELDS))
    audit.record(actor, "settings.terminology.created", term, changes)
    return term


@transaction.atomic
def update_term(actor: User, term: TerminologyOverride, data: dict[str, Any]) -> TerminologyOverride:
    _guard_organization_wide(actor, term.organization)
    before = audit.snapshot(term, TERM_FIELDS)
    for name in ("text_en", "text_bn"):
        if name in data:
            setattr(term, name, data[name].strip())
    _check_texts(term)
    term.updated_by = actor
    term.save()
    audit.record(actor, "settings.terminology.updated", term, audit.diff(before, audit.snapshot(term, TERM_FIELDS)))
    return term


@transaction.atomic
def remove_term(actor: User, term: TerminologyOverride) -> None:
    _guard_organization_wide(actor, term.organization)
    term.updated_by = actor
    term.deactivate(actor)
    audit.record(actor, "settings.terminology.deactivated", term, audit.diff({"is_active": True}, {"is_active": False}))


# ---------------------------------------------------------------- number series
DEFAULT_PATTERN = "{PREFIX}-{YYYY}-{SEQ:6}"
SERIES_FIELDS = ("doc_type", "fiscal_year", "prefix", "pattern", "reset", "digits")
CONFIG_FIELDS = ("prefix", "pattern", "reset", "digits")
OID_DOC_TYPE = "inventory.unit"  # printed as barcodes: Latin letters and digits only
MAX_NUMBER_LENGTH = 40  # the shortest column a document number is stored in
WAREHOUSE_ROOM = 12  # what `{WH}` is counted as when a pattern is checked
EVER = "ALL"

DOC_TYPE_RE = re.compile(r"^[a-z][a-z0-9_.]{0,59}$")
PREFIX_RE = re.compile(r"^[A-Z0-9][A-Z0-9/_-]{0,19}$")
_TOKEN_RE = re.compile(r"\{(PREFIX|FY|YYYY|YY|MM|DD|WH|SEQ:(?:[1-9]|1[0-2])|#{1,12})\}")
# English letters and digits, the Bangla block, and the separators file numbers use
_LITERAL_RE = re.compile(r"^[A-Za-z0-9\u0980-\u09ff/_.-]*$")
_TO_LATIN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def normalize_pattern(pattern: str) -> str:
    """Numbers are stored with Latin digits, also the fixed ones typed in Bangla."""
    return pattern.translate(_TO_LATIN)


def _sequence_width(token: str) -> int | None:
    if token.startswith("SEQ:"):
        return int(token[4:])
    return len(token) if token.startswith("#") else None


def check_pattern(pattern: str, reset: str = NumberReset.FISCAL_YEAR, *, prefix: str = "", doc_type: str = "") -> None:
    pattern = normalize_pattern(pattern)
    tokens = _TOKEN_RE.findall(pattern)
    if not _LITERAL_RE.match(_TOKEN_RE.sub("", pattern)):
        raise _invalid(
            "pattern",
            "Use only {PREFIX}, {FY}, {YYYY}, {YY}, {MM}, {DD}, {WH}, {SEQ:n} or {###}, letters, digits, "
            "'/', '_', '.' and '-'.",
            "শুধু {PREFIX}, {FY}, {YYYY}, {YY}, {MM}, {DD}, {WH}, {SEQ:n} বা {###}, অক্ষর, সংখ্যা, "
            "'/', '_', '.' ও '-' ব্যবহার করুন।",
        )
    if sum(_sequence_width(token) is not None for token in tokens) != 1:
        raise _invalid(
            "pattern",
            "The pattern needs exactly one counter: {SEQ:n} or {###}.",
            "প্যাটার্নে ঠিক একটি গণনাকারী থাকতে হবে: {SEQ:n} বা {###}।",
        )
    year = any(token in tokens for token in ("FY", "YYYY", "YY"))
    if "DD" in tokens and "MM" not in tokens:
        raise _invalid("pattern", "{DD} needs {MM}.", "{DD} থাকলে {MM}-ও লাগবে।")
    if reset == NumberReset.FISCAL_YEAR and not year:
        raise _invalid(
            "pattern",
            "The pattern needs {FY}, {YYYY} or {YY}: the counter restarts every fiscal year.",
            "প্যাটার্নে {FY}, {YYYY} অথবা {YY} থাকতে হবে: প্রতি অর্থবছরে গণনা নতুন করে শুরু হয়।",
        )
    if reset == NumberReset.MONTH and not (year and "MM" in tokens):
        raise _invalid(
            "pattern",
            "The pattern needs {MM} and a year: the counter restarts every month.",
            "প্যাটার্নে {MM} ও বছর থাকতে হবে: প্রতি মাসে গণনা নতুন করে শুরু হয়।",
        )
    if doc_type == OID_DOC_TYPE and not pattern.isascii():
        raise _invalid(
            "pattern", "Object IDs are printed as barcodes: Latin only.", "বস্তু আইডি বারকোডে ছাপা হয়: শুধু ল্যাটিন।"
        )
    sizes = {"PREFIX": len(prefix), "FY": 7, "YYYY": 4, "YY": 2, "MM": 2, "DD": 2, "WH": WAREHOUSE_ROOM}
    length = len(_TOKEN_RE.sub("", pattern)) + sum(_sequence_width(x) or sizes[x] for x in tokens)
    if length > MAX_NUMBER_LENGTH:
        raise _invalid(
            "pattern",
            f"The numbers would be longer than {MAX_NUMBER_LENGTH} characters.",
            f"নম্বর {MAX_NUMBER_LENGTH} অক্ষরের বেশি হয়ে যাবে।",
        )


def render(
    pattern: str,
    prefix: str,
    fiscal_year: FiscalYear,
    sequence: int,
    *,
    day: date,
    reset: str = NumberReset.FISCAL_YEAR,
    warehouse_code: str = "",
) -> str:
    # With a month in the number, or no fiscal-year reset, the year is the calendar one. Otherwise it is the year the
    # fiscal year starts in: a calendar year would repeat across the reset.
    calendar = "{MM}" in pattern or reset != NumberReset.FISCAL_YEAR
    year = day.year if calendar else fiscal_year.start_date.year
    values = {
        "PREFIX": prefix,
        "FY": str(fiscal_year.code),
        "YYYY": str(year),
        "YY": f"{year % 100:02d}",
        "MM": f"{day.month:02d}",
        "DD": f"{day.day:02d}",
        "WH": warehouse_code,
    }

    def value(match: re.Match[str]) -> str:
        name = match.group(1)
        width = _sequence_width(name)
        return values[name] if width is None else str(sequence).zfill(width)

    return _TOKEN_RE.sub(value, pattern)


def _fiscal_year(organization: Organization, day: date) -> FiscalYear:
    year = org_selectors.fiscal_years(organization).filter(start_date__lte=day, end_date__gte=day).first()
    return year or org_services.get_or_create_fiscal_year(None, organization, day)


def _period(reset: str, fiscal_year: FiscalYear, day: date) -> str:
    if reset == NumberReset.MONTH:
        return f"{day:%Y-%m}"
    return EVER if reset == NumberReset.NEVER else str(fiscal_year.code)


def _per_warehouse(pattern: str) -> bool:
    return "{WH}" in pattern


def next_number(
    organization: Organization,
    doc_type: str,
    day: date,
    *,
    default_prefix: str | None = None,
    prefix: str | None = None,
    warehouse_id: uuid.UUID | None = None,
) -> str:
    """Take the next number of `doc_type` for the day.

    Must run inside the transaction that stores the document: the series row stays locked until that transaction ends,
    so a rollback gives the number back and numbers have no gaps. A new period starts at 1, with the prefix, pattern,
    reset and digits of the series (or `default_prefix` for a type never numbered before). `prefix` replaces the
    series' prefix in this number (a prefix that is a setting of its own, like the OID's). `warehouse_id` is the
    document's warehouse, needed when the pattern holds `{WH}`.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("next_number() must be called inside transaction.atomic() of the document that uses it")
    if not DOC_TYPE_RE.match(doc_type):
        raise ValueError(f"Invalid document type {doc_type!r}")
    fiscal_year = _fiscal_year(organization, day)
    existing = NumberSeries.objects.for_org(organization).filter(doc_type=doc_type)
    fallback = {
        "prefix": default_prefix or doc_type.split(".")[-1].upper()[:20],
        "pattern": DEFAULT_PATTERN,
        "reset": NumberReset.FISCAL_YEAR,
        "digits": NumberDigits.LATIN,
    }
    while True:
        config = existing.values(*CONFIG_FIELDS).first() or fallback
        per_warehouse = _per_warehouse(config["pattern"])
        if per_warehouse and warehouse_id is None:
            raise UnprocessableError(
                "This number series counts per warehouse.",
                message_bn="এই নম্বর সিরিজ গুদামভিত্তিক।",
                code="series_needs_warehouse",
            )
        key: dict[str, Any] = {
            "period": _period(config["reset"], fiscal_year, day),
            "warehouse_id": warehouse_id if per_warehouse else None,
        }
        series = existing.filter(**key).select_for_update().first()
        if series is None:
            _start_counter(organization, doc_type, fiscal_year, key, fallback)
            continue
        # the configuration may have changed while this waited for the row
        if (_period(series.reset, fiscal_year, day), _per_warehouse(series.pattern)) == (key["period"], per_warehouse):
            break
    sequence = series.next_value
    series.next_value = sequence + 1
    series.save(update_fields=["next_value"])
    number = render(
        series.pattern,
        prefix or series.prefix,
        fiscal_year,
        sequence,
        day=day,
        reset=series.reset,
        warehouse_code=series.warehouse.code if series.warehouse else "",
    )
    if len(number) > MAX_NUMBER_LENGTH:
        raise UnprocessableError(
            f"The number {number} is longer than {MAX_NUMBER_LENGTH} characters. Shorten the number pattern.",
            message_bn="নম্বরটি অনেক বড়। নম্বরের প্যাটার্ন ছোট করুন।",
            code="number_too_long",
        )
    return number


def _start_counter(
    organization: Organization, doc_type: str, fiscal_year: FiscalYear, key: dict[str, Any], fallback: dict[str, Any]
) -> None:
    """The row of a new period or warehouse. It copies the configuration under a lock on the row it copies, so a change
    of configuration cannot slip in between, and starts no lower than the period's shared counter."""
    existing = NumberSeries.objects.for_org(organization).filter(doc_type=doc_type)
    source = existing.select_for_update().order_by("created_at", "pk").first()
    config = {name: getattr(source, name) for name in CONFIG_FIELDS} if source else fallback
    shared = existing.filter(period=key["period"], warehouse=None).first() if key["warehouse_id"] else None
    # A concurrent first allocation blocks on the unique constraint and then finds the winner's row.
    NumberSeries.objects.get_or_create(
        organization=organization,
        doc_type=doc_type,
        **key,
        defaults={**config, "fiscal_year": fiscal_year, "next_value": shared.next_value if shared else 1},
    )


def _check_digits(digits: str, doc_type: str) -> None:
    if doc_type == OID_DOC_TYPE and digits != NumberDigits.LATIN:
        raise _invalid(
            "digits", "Object IDs are printed as barcodes: Latin only.", "বস্তু আইডি বারকোডে ছাপা হয়: শুধু ল্যাটিন।"
        )


def _check_prefix(prefix: str) -> None:
    if not PREFIX_RE.match(prefix):
        raise _invalid(
            "prefix",
            "The prefix is 1-20 characters: capital letters, digits, '/', '_' or '-'.",
            "প্রিফিক্স ১-২০ অক্ষর: বড় হাতের অক্ষর, সংখ্যা, '/', '_' বা '-'।",
        )


@transaction.atomic
def create_series(actor: User, organization: Organization, data: dict[str, Any]) -> NumberSeries:
    """Configure a document type's numbering for the current period. FUTURE(13.3): numbering administration."""
    _guard_organization_wide(actor, organization)
    doc_type = data["doc_type"]
    if not DOC_TYPE_RE.match(doc_type):
        raise _invalid(
            "doc_type",
            "Use lower-case letters, digits, '.' and '_'.",
            "ছোট হাতের অক্ষর, সংখ্যা, '.' ও '_' ব্যবহার করুন।",
        )
    pattern = normalize_pattern(data.get("pattern") or DEFAULT_PATTERN)
    reset = data.get("reset") or NumberReset.FISCAL_YEAR
    digits = data.get("digits") or NumberDigits.LATIN
    _check_prefix(data["prefix"])
    check_pattern(pattern, reset, prefix=data["prefix"], doc_type=doc_type)
    _check_digits(digits, doc_type)
    if NumberSeries.objects.for_org(organization).filter(doc_type=doc_type).exists():
        raise ConflictError(
            "This document type already has a series: change that one.",
            message_bn="এই ধরনের নথির সিরিজ আগে থেকেই আছে: সেটি পরিবর্তন করুন।",
        )
    day = timezone.localdate()
    fiscal_year = _fiscal_year(organization, day)
    series = NumberSeries.objects.create(
        organization=organization,
        doc_type=doc_type,
        fiscal_year=fiscal_year,
        period=_period(reset, fiscal_year, day),
        prefix=data["prefix"],
        pattern=pattern,
        reset=reset,
        digits=digits,
        created_by=actor,
        updated_by=actor,
    )
    changes = audit.diff({}, audit.snapshot(series, SERIES_FIELDS))
    audit.record(actor, "settings.number_series.created", series, changes)
    return series


@transaction.atomic
def update_series(actor: User, series: NumberSeries, data: dict[str, Any]) -> NumberSeries:
    """Change how a document type is numbered: every row of the type changes together. The counter is never set by
    hand; when the reset policy or the per-warehouse choice changes it carries on from the highest counter, so no
    number can come out twice."""
    organization = series.organization
    _guard_organization_wide(actor, organization)
    rows = NumberSeries.objects.for_org(organization).filter(doc_type=series.doc_type)
    locked = list(rows.select_related("fiscal_year").select_for_update(of=("self",)).order_by("pk"))
    series = next(row for row in locked if row.pk == series.pk)
    before = audit.snapshot(series, SERIES_FIELDS)
    wanted = {name: data.get(name, getattr(series, name)) for name in CONFIG_FIELDS}
    wanted["pattern"] = normalize_pattern(wanted["pattern"])
    if "prefix" in data:
        _check_prefix(wanted["prefix"])
    check_pattern(wanted["pattern"], wanted["reset"], prefix=wanted["prefix"], doc_type=series.doc_type)
    _check_digits(wanted["digits"], series.doc_type)
    restarts = wanted["reset"] != series.reset or _per_warehouse(wanted["pattern"]) != _per_warehouse(series.pattern)
    rows.update(**wanted, updated_by=actor, updated_at=timezone.now())
    if restarts:
        floor = max(row.next_value for row in locked)
        day = timezone.localdate()
        fiscal_year = _fiscal_year(organization, day)
        period = _period(wanted["reset"], fiscal_year, day)
        NumberSeries.objects.get_or_create(
            organization=organization,
            doc_type=series.doc_type,
            period=period,
            warehouse=None,
            defaults={**wanted, "fiscal_year": fiscal_year, "next_value": floor, "created_by": actor},
        )
        rows.filter(period=period, next_value__lt=floor).update(next_value=floor)
    series.refresh_from_db()
    changes = audit.diff(before, audit.snapshot(series, SERIES_FIELDS))
    audit.record(actor, "settings.number_series.updated", series, changes)
    return series
