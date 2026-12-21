"""Helpers for the warehouses tests. `two_orgs.a.user` holds every permission organization-wide."""

from __future__ import annotations

import pytest

from apps.warehouses import services as wh
from apps.warehouses.models import Location, Warehouse


@pytest.fixture
def actor(two_orgs):
    return two_orgs.a.user


@pytest.fixture
def org(two_orgs):
    return two_orgs.a.organization


@pytest.fixture
def make_unit(org):
    from core.organizations.models import OrgUnit

    def build(code: str = "STORES", name: str = "Stores", organization=None, **extra) -> OrgUnit:
        return OrgUnit.objects.create(
            organization=organization or org, code=code, name_en=name, type=extra.pop("type", "DEPOT"), **extra
        )

    return build


@pytest.fixture
def make_warehouse(actor, org):
    def build(code: str = "WH-A", organization=None, owner=None, **extra) -> Warehouse:
        body = {"code": code, "name_en": f"Warehouse {code}", **extra}
        return wh.create_warehouse(owner or actor, organization or org, body)

    return build


@pytest.fixture
def warehouse(make_warehouse):
    return make_warehouse()


@pytest.fixture
def make_location(actor):
    def build(warehouse: Warehouse, code: str = "Z1", parent: Location | None = None, owner=None, **extra) -> Location:
        return wh.create_location(
            owner or actor, warehouse, {"code": code, "parent": parent.pk if parent else None, **extra}
        )

    return build


@pytest.fixture
def uom(actor, org):
    from apps.masterdata import services as md

    return md.create_uom(actor, org, {"code": "EACH", "name_en": "Each", "uom_class": "COUNT"})


@pytest.fixture
def make_item_type(actor, org, uom):
    from apps.masterdata import services as md

    def build(code: str = "CONSUMABLE", organization=None):
        return md.create_item_type(
            actor, organization or org, {"code": code, "name_en": code.title(), "default_uom": uom.pk}
        )

    return build


@pytest.fixture
def item_type(make_item_type):
    return make_item_type()


@pytest.fixture
def make_item(actor, org, item_type):
    from apps.masterdata import services as md

    def build(name: str = "Laptop", organization=None, owner=None, kind=None, **extra):
        organization = organization or org
        category = md.create_category(
            owner or actor,
            organization,
            {"code": f"C{name[:4].upper()}", "name_en": f"Cat {name}", "sku_prefix": "TST"},
        )
        body = {"name_en": name, "category": category.pk, "item_type": (kind or item_type).pk, **extra}
        return md.create_item(owner or actor, organization, body)

    return build
