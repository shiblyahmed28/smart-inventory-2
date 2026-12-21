"""Scan resolve (7.2): what a value names, within the caller's scope."""

from __future__ import annotations

import uuid

import pytest
from django.apps import apps as django_apps

from apps.identification.services import printing, templates
from apps.inventory import selectors as inventory_selectors
from apps.inventory.services import units
from apps.inventory.tests.world import build_world
from apps.warehouses import services as wh
from core.organizations.tests.fixtures import client_for, grant
from core.settings_registry import services as settings_services

pytestmark = pytest.mark.django_db

URL, VIEW = "/api/v1/scan/resolve/", "inventory.stock.view"


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


def viewer(two_orgs, warehouses: list[uuid.UUID], *codes: str):
    user = two_orgs.new_user()
    grant(user, two_orgs.a.organization, list(codes or (VIEW,)), "WAREHOUSES", default_warehouses=warehouses)
    return client_for(user, two_orgs.a.organization)


def scan(client, value: str):
    return client.post(URL, {"value": value}, format="json")


def test_every_kind_of_value_resolves(two_orgs, world):
    client = two_orgs.a.client
    by_sku = scan(client, world.item.code).json()
    assert by_sku["target_type"] == "ITEM" and by_sku["item_id"] == str(world.item.pk)
    lotted = world.new_item("Milk", tracking_mode="LOT")
    lot = units.create_lot(world.actor, world.org, {"item": lotted.pk, "lot_no": "L1"})
    templates.ensure_default_templates(world.org)
    template = templates.LabelTemplate.objects.for_org(world.org).get(code="SMALL")
    printing.print_labels(world.actor, world.org, template, [printing.Target("LOT", lot.pk)], "ZPL")
    found = scan(client, f"SI:LOT:LOT-{lot.pk.hex[-12:].upper()}").json()
    assert found["target_type"] == "LOT" and found["lot_no"] == "L1" and found["item_id"] == str(lotted.pk)
    serial = world.new_item("Camera", tracking_mode="SERIALIZED")
    world.post("RECEIPT", world.line(1, item=serial, target=world.a, serial_no="SN-9"))
    unit = inventory_selectors.units(world.org).get()
    got = scan(client, unit.oid).json()
    assert got["unit_id"] == str(unit.pk) and got["location_id"] == str(world.a.pk)
    place = inventory_selectors.identifiers(world.org).get(target_type="LOCATION", target_id=world.a.pk)
    assert scan(client, place.value).json()["location_id"] == str(world.a.pk)
    assert scan(client, f"SI:ITEM:{place.value}").status_code == 404  # the code says it is something else


def test_out_of_scope_is_not_found(two_orgs, world):
    serial = world.new_item("Camera", tracking_mode="SERIALIZED")
    world.post("RECEIPT", world.line(1, item=serial, target=world.a, serial_no="SN-9"))
    unit = inventory_selectors.units(world.org).get()
    place = inventory_selectors.identifiers(world.org).get(target_type="LOCATION", target_id=world.a.pk)
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-Z", "name_en": "Far"})
    outsider = viewer(two_orgs, [far.pk])
    for value in (unit.oid, place.value):
        assert scan(outsider, value).status_code == 404, value
        assert scan(two_orgs.b.client, value).status_code == 404, value
        assert scan(viewer(two_orgs, [world.warehouse.pk]), value).status_code == 200, value
    assert scan(two_orgs.b.client, world.item.code).status_code == 404
    assert scan(viewer(two_orgs, [world.warehouse.pk], "masterdata.item.view"), unit.oid).status_code == 403


def test_bad_requests_and_unknown_values(two_orgs, world):
    client = two_orgs.a.client
    assert client.post(URL, {}, format="json").status_code == 400
    assert scan(client, "x" * 301).status_code == 400
    assert scan(client, "nothing-has-this").status_code == 404
    assert scan(client, "   ").status_code in (400, 404)


def test_what_the_scanner_adds_is_removed(two_orgs, world):
    settings_services.set_value(world.actor, "identification.scan_prefix", "]C1", organization=world.org)
    settings_services.set_value(world.actor, "identification.scan_suffix", "$", organization=world.org)
    assert scan(two_orgs.a.client, f"]C1{world.item.code}$").json()["item_id"] == str(world.item.pk)


def test_an_inactive_item_or_a_code_left_without_its_target_is_not_found(two_orgs, world):
    # import-linter keeps the models out of this app, and no service would leave an orphan behind
    django_apps.get_model("inventory", "InventoryIdentifier").objects.create(
        organization=world.org, target_type="LOT", target_id=uuid.uuid4(), technology="BARCODE", value="ORPHAN-1"
    )
    assert scan(two_orgs.a.client, "ORPHAN-1").status_code == 404
    world.item.is_active = False
    world.item.save()
    assert scan(two_orgs.a.client, world.item.code).status_code == 404
