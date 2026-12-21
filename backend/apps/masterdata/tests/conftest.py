"""Helpers for the master data tests. `two_orgs.a.user` holds every permission organization-wide."""

from __future__ import annotations

import pytest

from apps.masterdata import services as md
from apps.masterdata.models import UOM


@pytest.fixture
def actor(two_orgs):
    return two_orgs.a.user


@pytest.fixture
def org(two_orgs):
    return two_orgs.a.organization


@pytest.fixture
def make_uom(actor, org):
    def build(code: str, uom_class: str = "COUNT", organization=None, **extra) -> UOM:
        return md.create_uom(
            actor, organization or org, {"code": code, "name_en": code.title(), "uom_class": uom_class, **extra}
        )

    return build


@pytest.fixture
def category(actor, org):
    return md.create_category(actor, org, {"code": "ELECTRICAL", "name_en": "Electrical", "sku_prefix": "ELE"})


@pytest.fixture
def item_type(actor, org, make_uom):
    return md.create_item_type(
        actor, org, {"code": "CONSUMABLE", "name_en": "Consumable", "default_uom": make_uom("EACH").pk}
    )


@pytest.fixture
def make_item(actor, org, category, item_type):
    def build(name: str = "Laptop", organization=None, owner=None, **extra):
        body = {"name_en": name, "category": category.pk, "item_type": item_type.pk, **extra}
        return md.create_item(owner or actor, organization or org, body)

    return build


@pytest.fixture
def make_employee(org):
    from core.accounts.models import Employee

    def build(number: str = "E-1", name: str = "Abdur Rahim", organization=None, **extra) -> Employee:
        return Employee.objects.create(
            organization=organization or org,
            employee_no=number,
            name_en=name,
            name_bn=extra.pop("name_bn", ""),
            **extra,
        )

    return build


@pytest.fixture
def make_unit(org):
    from core.organizations.models import OrgUnit

    def build(code: str = "STORES", name: str = "Stores", organization=None, **extra) -> OrgUnit:
        return OrgUnit.objects.create(
            organization=organization or org, code=code, name_en=name, type=extra.pop("type", "DEPARTMENT"), **extra
        )

    return build
