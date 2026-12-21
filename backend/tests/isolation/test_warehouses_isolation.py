"""Warehouses and locations through the isolation rules (invariant 11): another organization's rows are 404."""

import pytest
from django.urls import reverse

from apps.warehouses import services as wh
from tests.isolation.harness import assert_isolated

pytestmark = pytest.mark.django_db


def _owner(two_orgs, org):
    return two_orgs.a.user if org == two_orgs.a.organization else two_orgs.b.user


def _warehouse(two_orgs, org):
    return wh.create_warehouse(_owner(two_orgs, org), org, {"code": "WH-A", "name_en": "Store A"})


def test_warehouses_are_isolated(two_orgs):
    assert_isolated(
        two_orgs,
        make_object=lambda org: _warehouse(two_orgs, org),
        detail_url=lambda obj: reverse("warehouse-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("warehouse-list"),
    )


def test_locations_are_isolated(two_orgs):
    def make(org):
        return wh.create_location(_owner(two_orgs, org), _warehouse(two_orgs, org), {"code": "A"})

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda obj: reverse("location-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("location-list"),
    )


def test_the_tree_and_the_levels_never_cross_organizations(two_orgs):
    mine, theirs = _warehouse(two_orgs, two_orgs.a.organization), _warehouse(two_orgs, two_orgs.b.organization)
    client = two_orgs.a.client
    assert client.get(reverse("warehouse-locations", kwargs={"pk": mine.pk})).status_code == 200
    assert client.get(reverse("warehouse-locations", kwargs={"pk": theirs.pk})).status_code == 404
    assert client.get(reverse("location-levels"), {"warehouse": str(theirs.pk)}).status_code == 404
    wh.set_levels(two_orgs.b.user, two_orgs.b.organization, None, [{"name_en": "Secret"}])
    assert [r["name_en"] for r in client.get(reverse("location-levels")).json()] == [
        "Zone", "Aisle", "Rack", "Shelf", "Bin"
    ]  # fmt: skip


def test_system_locations_and_codes_do_not_collide_across_organizations(two_orgs):
    one, two = _warehouse(two_orgs, two_orgs.a.organization), _warehouse(two_orgs, two_orgs.b.organization)
    assert one.code == two.code and one.pk != two.pk  # the same code in two organizations is fine
    from apps.warehouses.models import Location

    assert Location.objects.filter(warehouse=one).count() == Location.objects.filter(warehouse=two).count() == 4


def _item_and_type(two_orgs, org):
    from apps.masterdata import services as md

    owner = _owner(two_orgs, org)
    uom = md.create_uom(owner, org, {"code": "EA", "name_en": "Each", "uom_class": "COUNT"})
    kind = md.create_item_type(owner, org, {"code": "K", "name_en": "Kind", "default_uom": uom.pk})
    category = md.create_category(owner, org, {"code": "C", "name_en": "Cat", "sku_prefix": "CAT"})
    return md.create_item(owner, org, {"name_en": "Thing", "category": category.pk, "item_type": kind.pk}), kind


def test_item_warehouse_policies_are_isolated(two_orgs):
    def make(org):
        item, _kind = _item_and_type(two_orgs, org)
        return wh.create_item_policy(_owner(two_orgs, org), _warehouse(two_orgs, org), {"item": item.pk})

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda obj: reverse("item-warehouse-policy-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("item-warehouse-policy-list"),
    )


def test_item_type_rules_are_isolated(two_orgs):
    def make(org):
        _item, kind = _item_and_type(two_orgs, org)
        return wh.create_type_rule(_owner(two_orgs, org), _warehouse(two_orgs, org), {"item_type": kind.pk})

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda obj: reverse("type-rule-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("type-rule-list"),
    )


def test_the_team_never_crosses_organizations(two_orgs):
    mine, theirs = _warehouse(two_orgs, two_orgs.a.organization), _warehouse(two_orgs, two_orgs.b.organization)
    client = two_orgs.a.client
    assert client.get(reverse("warehouse-team", kwargs={"pk": mine.pk})).status_code == 200
    assert client.get(reverse("warehouse-team", kwargs={"pk": theirs.pk})).status_code == 404


def test_a_policy_cannot_name_another_organizations_warehouse_or_item(two_orgs):
    mine_item, mine_kind = _item_and_type(two_orgs, two_orgs.a.organization)
    theirs = _warehouse(two_orgs, two_orgs.b.organization)
    client = two_orgs.a.client
    body = {"item": str(mine_item.pk), "warehouse": str(theirs.pk)}
    assert client.post(reverse("item-warehouse-policy-list"), body, format="json").status_code == 404
    rule = {"item_type": str(mine_kind.pk), "warehouse": str(theirs.pk)}
    assert client.post(reverse("type-rule-list"), rule, format="json").status_code == 404
    other_item, _ = _item_and_type(two_orgs, two_orgs.b.organization)
    mine = _warehouse(two_orgs, two_orgs.a.organization)
    cross = {"item": str(other_item.pk), "warehouse": str(mine.pk)}
    assert client.post(reverse("item-warehouse-policy-list"), cross, format="json").status_code == 400


def test_a_role_or_assignment_cannot_hold_another_organizations_warehouse(two_orgs):
    from core.common.exceptions import ValidationFailed
    from core.rbac import services

    theirs = _warehouse(two_orgs, two_orgs.b.organization)
    with pytest.raises(ValidationFailed):
        services.create_role(
            None, two_orgs.a.organization,
            {"code": "X", "name_en": "X", "default_scope_type": "WAREHOUSES", "default_warehouses": [theirs.pk]},
        )  # fmt: skip
