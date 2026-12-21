"""Master data through the isolation rules (invariant 11): another organization's rows are 404 and never listed."""

import pytest
from django.urls import reverse

from apps.masterdata import services as md
from apps.masterdata.models import Party
from tests.isolation.harness import assert_isolated

pytestmark = pytest.mark.django_db


def _owner(two_orgs, org):
    return two_orgs.a.user if org == two_orgs.a.organization else two_orgs.b.user


def _units(two_orgs, org):
    owner = _owner(two_orgs, org)
    return (
        md.create_uom(owner, org, {"code": "BOX", "name_en": "Box", "uom_class": "COUNT"}),
        md.create_uom(owner, org, {"code": "PCS", "name_en": "Piece", "uom_class": "COUNT"}),
    )


def _an_item(two_orgs, org):
    owner = _owner(two_orgs, org)
    unit = md.create_uom(owner, org, {"code": "PCS", "name_en": "Piece", "uom_class": "COUNT"})
    category = md.create_category(owner, org, {"code": "A", "name_en": "A"})
    kind = md.create_item_type(owner, org, {"code": "A", "name_en": "A", "default_uom": unit.pk})
    return md.create_item(owner, org, {"name_en": "Laptop", "category": category.pk, "item_type": kind.pk})


MAKERS = {
    "uom": lambda two_orgs, org: _units(two_orgs, org)[0],
    "uom-conversion": lambda two_orgs, org: md.create_conversion(
        _owner(two_orgs, org),
        org,
        {"from_uom": _units(two_orgs, org)[0].pk, "to_uom": _units(two_orgs, org)[1].pk, "factor": 12},
    ),
    "category": lambda two_orgs, org: md.create_category(_owner(two_orgs, org), org, {"code": "A", "name_en": "A"}),
    "item-type": lambda two_orgs, org: md.create_item_type(_owner(two_orgs, org), org, {"code": "A", "name_en": "A"}),
    "brand": lambda two_orgs, org: md.create_brand(_owner(two_orgs, org), org, {"code": "A", "name_en": "A"}),
    "manufacturer": lambda two_orgs, org: md.create_manufacturer(
        _owner(two_orgs, org), org, {"code": "A", "name_en": "A"}
    ),
    "item": lambda two_orgs, org: _an_item(two_orgs, org),
    "supplier": lambda two_orgs, org: md.create_supplier(_owner(two_orgs, org), org, {"code": "S1", "name_en": "S"}),
    "party": lambda two_orgs, org: md.create_party(
        _owner(two_orgs, org), org, {"party_type": "CUSTOMER", "name_en": "Site"}
    ),
    "custom-field": lambda two_orgs, org: md.create_custom_field(
        _owner(two_orgs, org), org, {"entity": "ITEM", "code": "ram", "label_en": "RAM", "data_type": "TEXT"}
    ),
}


@pytest.mark.parametrize("name", sorted(MAKERS))
def test_masters_are_isolated(two_orgs, name):
    def make(org):
        if name == "uom-conversion":  # needs its two units created once per organization
            owner = _owner(two_orgs, org)
            box = md.create_uom(owner, org, {"code": "BOX", "name_en": "Box", "uom_class": "COUNT"})
            pcs = md.create_uom(owner, org, {"code": "PCS", "name_en": "Piece", "uom_class": "COUNT"})
            return md.create_conversion(owner, org, {"from_uom": box.pk, "to_uom": pcs.pk, "factor": 12})
        return MAKERS[name](two_orgs, org)

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda obj: reverse(f"{name}-detail", kwargs={"pk": obj.pk}),
        list_url=reverse(f"{name}-list"),
    )


def test_an_item_search_never_crosses_organizations(two_orgs):
    mine, theirs = _an_item(two_orgs, two_orgs.a.organization), _an_item(two_orgs, two_orgs.b.organization)
    for term in ("Laptop", mine.code, "ELE", "ITM"):
        found = two_orgs.a.client.get(reverse("item-list"), {"search": term}).json()["results"]
        assert {row["id"] for row in found} <= {str(mine.pk)} and str(theirs.pk) not in {row["id"] for row in found}


def test_a_party_search_never_crosses_organizations(two_orgs):
    for tenant in (two_orgs.a, two_orgs.b):
        md.create_party(tenant.user, tenant.organization, {"party_type": "CUSTOMER", "name_en": "Shared Name Site"})
    mine = two_orgs.a.client.get(reverse("party-list"), {"search": "Shared"}).json()["results"]
    theirs = {str(p.pk) for p in Party.objects.filter(organization=two_orgs.b.organization)}
    assert len(mine) == 1 and not {row["id"] for row in mine} & theirs
