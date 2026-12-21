"""Definitions and the resolver: precedence over the four levels, validation, cache version."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from core.audit.models import AuditLog
from core.common.exceptions import ValidationFailed
from core.organizations.tests.factories import make_org
from core.settings_registry import registry, selectors, services
from core.settings_registry.models import SettingValue
from core.settings_registry.registry import Level, ModuleDef, SettingDef, SettingType

pytestmark = pytest.mark.django_db

KEY = "testing.scan_mode"


@pytest.fixture
def definition():
    item = SettingDef(
        KEY, SettingType.CHOICE, "none", "Scan mode", "স্ক্যান", levels=frozenset(Level),
        choices=("none", "optional", "barcode", "rfid", "both"),
    )  # fmt: skip
    registry.register(item)
    yield item
    registry.unregister(KEY)


@pytest.fixture
def organization():
    return make_org()


def test_precedence_across_the_four_levels(definition, organization):
    warehouse, item = uuid.uuid4(), uuid.uuid4()

    def resolved():
        result = selectors.resolve(KEY, org=organization, warehouse=warehouse, item=item)
        return result.value, result.source

    assert resolved() == ("none", "DEFAULT")
    services.set_value(None, KEY, "optional")
    assert resolved() == ("optional", "SYSTEM")
    services.set_value(None, KEY, "barcode", organization=organization)
    assert resolved() == ("barcode", "ORGANIZATION")
    services.set_value(None, KEY, "rfid", organization=organization, warehouse_id=warehouse)
    assert resolved() == ("rfid", "WAREHOUSE")
    services.set_value(None, KEY, "both", organization=organization, item_id=item)
    assert resolved() == ("both", "ITEM")

    # Removing an override falls back one level at a time.
    services.set_value(None, KEY, None, organization=organization, item_id=item)
    assert resolved() == ("rfid", "WAREHOUSE")
    services.set_value(None, KEY, None, organization=organization, warehouse_id=warehouse)
    assert resolved() == ("barcode", "ORGANIZATION")
    services.set_value(None, KEY, None, organization=organization)
    assert resolved() == ("optional", "SYSTEM")
    services.set_value(None, KEY, None)
    assert resolved() == ("none", "DEFAULT")


def test_another_organization_warehouse_or_item_does_not_see_the_override(definition, organization):
    warehouse = uuid.uuid4()
    services.set_value(None, KEY, "rfid", organization=organization, warehouse_id=warehouse)
    assert selectors.get(KEY, org=organization, warehouse=uuid.uuid4()) == "none"
    assert selectors.get(KEY, org=make_org("ORG-B"), warehouse=warehouse) == "none"
    assert selectors.get(KEY) == "none"


def test_a_level_the_definition_does_not_allow_is_refused(organization):
    with pytest.raises(ValidationFailed):
        services.set_value(None, "org.date_format", "YYYY-MM-DD", organization=organization, item_id=uuid.uuid4())


def test_a_warehouse_value_needs_its_organization(definition):
    with pytest.raises(ValueError, match="needs its organization"):
        services.set_value(None, KEY, "rfid", warehouse_id=uuid.uuid4())


def test_values_are_cached_and_a_change_replaces_them(definition, organization, django_assert_num_queries):
    services.set_value(None, KEY, "barcode", organization=organization)
    assert selectors.get(KEY, org=organization) == "barcode"
    with django_assert_num_queries(0):
        assert selectors.get(KEY, org=organization) == "barcode"
    services.set_value(None, KEY, "rfid", organization=organization)
    assert selectors.get(KEY, org=organization) == "rfid"


def test_clearing_something_never_set_writes_nothing(definition, organization):
    services.set_value(None, KEY, None, organization=organization)
    assert not SettingValue.objects.exists()
    assert not AuditLog.objects.filter(action__startswith="settings.").exists()


def test_every_change_is_audited_with_before_and_after(definition, organization):
    services.set_value(None, KEY, "barcode", organization=organization)
    services.set_value(None, KEY, "rfid", organization=organization)
    services.set_value(None, KEY, None, organization=organization)
    entries = list(AuditLog.objects.filter(action__startswith="settings.value.").order_by("id"))
    assert [(e.action, e.changes["before"], e.changes["after"]) for e in entries] == [
        ("settings.value.changed", None, "barcode"),
        ("settings.value.changed", "barcode", "rfid"),
        ("settings.value.cleared", "rfid", None),
    ]
    assert {e.organization_id for e in entries} == {organization.pk}


@pytest.mark.parametrize(
    ("type_", "extra", "good", "bad"),
    [
        (SettingType.BOOL, {}, True, ["yes", 1, None]),
        (SettingType.INT, {"minimum": 1, "maximum": 5}, 3, [0, 6, "3", True, 2.5]),
        (SettingType.TEXT, {}, "hello", [3, "x" * 2001]),
        (SettingType.CHOICE, {"choices": ("a", "b")}, "a", ["c", ["a"]]),
        (SettingType.MULTI_CHOICE, {"choices": ("a", "b")}, ["b", "a"], [[], ["c"], "a"]),
    ],
)
def test_values_are_validated_by_type(type_, extra, good, bad):
    definition = SettingDef("testing.typed", type_, good, "T", "T", **extra)
    definition.clean(good)
    for value in bad:
        with pytest.raises(registry.InvalidValue):
            definition.clean(value)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"key": "NoDot", "type": SettingType.BOOL, "default": True},
        {"key": "testing.bad_default", "type": SettingType.INT, "default": "ten"},
        {"key": "testing.secret_int", "type": SettingType.INT, "default": 1, "secret": True},
    ],
)
def test_a_bad_definition_cannot_be_registered(kwargs: dict[str, Any]):
    with pytest.raises(ValueError):
        registry.register(SettingDef(name_en="x", name_bn="x", **kwargs))


def test_two_apps_cannot_register_one_key_differently(definition):
    registry.register(definition)  # the same definition again is fine
    with pytest.raises(ValueError, match="already registered"):
        registry.register(SettingDef(KEY, SettingType.BOOL, False, "Other", "Other"))


def test_a_module_flag_cannot_be_registered_twice_differently():
    with pytest.raises(ValueError, match="already registered"):
        registry.register_module(ModuleDef("rfid", "Something else", "অন্য কিছু"))


def test_the_first_definitions_are_registered():
    keys = {d.key for d in registry.definitions()}
    assert {"org.date_format", "org.bangla_digits", "files.max_upload_mb", "files.allowed_types"} <= keys
    assert {m.key for m in registry.modules()} >= {
        "procurement", "outbound", "custody", "gate_pass", "condemnation", "rfid", "ble", "ai", "sms",
    }  # fmt: skip
