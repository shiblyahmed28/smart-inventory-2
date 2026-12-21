"""Item-warehouse policies and item type rules (4.2): the services, `is_item_allowed`, and the API."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.warehouses import selectors
from apps.warehouses import services as wh
from apps.warehouses.models import ItemTypeWarehouseRule, ItemWarehousePolicy
from core.audit.models import AuditLog
from core.common.exceptions import ConflictError, PermissionDeniedError, UnprocessableError, ValidationFailed
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

VIEW = "warehouses.warehouse.view"
POLICY = "warehouses.policy.manage"


@pytest.fixture
def item(make_item):
    return make_item("Paper A4")


# ---------------------------------------------------------------- is_item_allowed
def test_an_item_is_allowed_unless_a_policy_or_a_type_rule_says_no(actor, warehouse, item):
    assert selectors.is_item_allowed(item, warehouse)
    assert selectors.item_decision(item, warehouse).source == selectors.Source.DEFAULT
    wh.create_type_rule(actor, warehouse, {"item_type": item.item_type_id, "is_allowed": False})
    decision = selectors.item_decision(item, warehouse)
    assert not decision.allowed and decision.source == selectors.Source.TYPE_RULE
    with pytest.raises(UnprocessableError) as refused:
        selectors.ensure_item_allowed(item, warehouse)
    assert refused.value.code == "item_not_allowed"


def test_the_policy_of_the_item_wins_over_the_rule_of_its_type(actor, warehouse, item):
    wh.create_type_rule(actor, warehouse, {"item_type": item.item_type_id, "is_allowed": False})
    policy = wh.create_item_policy(actor, warehouse, {"item": item.pk, "is_allowed": True})
    decision = selectors.item_decision(item, warehouse)
    assert decision.allowed and decision.source == selectors.Source.POLICY
    wh.update_item_policy(actor, policy, {"is_allowed": False})
    assert not selectors.is_item_allowed(item, warehouse)
    wh.delete_item_policy(actor, policy)  # back to the rule of the type
    assert selectors.item_decision(item, warehouse).source == selectors.Source.TYPE_RULE


def test_a_rule_and_a_policy_apply_to_their_own_warehouse_only(actor, warehouse, make_warehouse, item):
    other = make_warehouse("WH-B")
    wh.create_item_policy(actor, warehouse, {"item": item.pk, "is_allowed": False})
    assert not selectors.is_item_allowed(item, warehouse) and selectors.is_item_allowed(item, other)
    assert selectors.is_item_allowed(item, other.pk)  # an id is accepted too


# ---------------------------------------------------------------- policy service
def test_a_policy_keeps_the_levels_lead_time_default_location_and_class(actor, warehouse, item, make_location):
    shelf = make_location(warehouse, "S1")
    policy = wh.create_item_policy(
        actor, warehouse,
        {"item": item.pk, "min_qty": "10", "max_qty": "100.5", "reorder_point": "25", "reorder_qty": "50",
         "lead_time_days": 14, "default_location": shelf.pk, "abc_class": "A"},
    )  # fmt: skip
    policy.refresh_from_db()
    assert (policy.min_qty, policy.max_qty, policy.reorder_point, policy.reorder_qty) == (
        Decimal("10"), Decimal("100.5"), Decimal("25"), Decimal("50"),
    )  # fmt: skip
    assert policy.lead_time_days == 14 and policy.default_location_id == shelf.pk and policy.abc_class == "A"
    assert policy.is_allowed  # the default
    entry = AuditLog.objects.get(action="warehouses.policy.created", object_id=policy.pk)
    assert entry.changes["after"]["abc_class"] == "A"


@pytest.mark.parametrize(
    ("body", "field", "code"),
    [
        ({"min_qty": "-1"}, "min_qty", "negative"),
        ({"reorder_point": "-0.5"}, "reorder_point", "negative"),
        ({"min_qty": "50", "max_qty": "10"}, "max_qty", "range"),
        ({"lead_time_days": -3}, "lead_time_days", "negative"),
        ({"abc_class": "Z"}, "abc_class", "invalid_choice"),
        ({"item": "00000000-0000-0000-0000-000000000000"}, "item", "not_found"),
    ],
)
def test_a_bad_policy_is_refused_and_nothing_is_saved(actor, warehouse, item, body, field, code):
    data = {"item": item.pk, **body}
    with pytest.raises(ValidationFailed) as refused:
        wh.create_item_policy(actor, warehouse, data)
    assert refused.value.details[0]["field"] == field and refused.value.details[0]["code"] == code
    assert ItemWarehousePolicy.objects.count() == 0


def test_the_default_location_must_be_an_active_place_of_the_same_warehouse(
    actor, warehouse, make_warehouse, item, make_location
):
    elsewhere = make_location(make_warehouse("WH-B"), "S1")
    for bad in (elsewhere.pk, warehouse.locations.get(system_type="IN_TRANSIT").pk):
        with pytest.raises(ValidationFailed):
            wh.create_item_policy(actor, warehouse, {"item": item.pk, "default_location": bad})
    shelf = make_location(warehouse, "S9")
    policy = wh.create_item_policy(actor, warehouse, {"item": item.pk, "default_location": shelf.pk})
    cleared = wh.update_item_policy(actor, policy, {"default_location": None})
    assert cleared.default_location_id is None


def test_one_policy_per_item_and_warehouse(actor, warehouse, item):
    wh.create_item_policy(actor, warehouse, {"item": item.pk})
    with pytest.raises(ConflictError) as dup:
        wh.create_item_policy(actor, warehouse, {"item": item.pk})
    assert dup.value.code == "duplicate_policy"


def test_the_database_refuses_negative_levels_and_a_maximum_below_the_minimum(warehouse, item, org):
    from django.db import IntegrityError, transaction

    for bad in ({"min_qty": "-1"}, {"min_qty": "5", "max_qty": "1"}):
        with pytest.raises(IntegrityError), transaction.atomic():
            ItemWarehousePolicy.objects.create(organization=org, item=item, warehouse=warehouse, **bad)


def test_another_organizations_item_is_not_found(actor, warehouse, two_orgs, make_item):
    from apps.masterdata import services as md

    theirs_uom = md.create_uom(
        two_orgs.b.user, two_orgs.b.organization, {"code": "EA", "name_en": "E", "uom_class": "COUNT"}
    )
    kind = md.create_item_type(
        two_orgs.b.user, two_orgs.b.organization, {"code": "K", "name_en": "K", "default_uom": theirs_uom.pk}
    )
    foreign = make_item("Foreign", organization=two_orgs.b.organization, owner=two_orgs.b.user, kind=kind)
    with pytest.raises(ValidationFailed):
        wh.create_item_policy(actor, warehouse, {"item": foreign.pk})
    with pytest.raises(ValidationFailed):
        wh.create_type_rule(actor, warehouse, {"item_type": kind.pk})


def test_deleting_a_policy_is_audited_and_the_row_is_gone(actor, warehouse, item):
    policy = wh.create_item_policy(actor, warehouse, {"item": item.pk, "min_qty": "3"})
    pk = policy.pk
    wh.delete_item_policy(actor, policy)
    assert not ItemWarehousePolicy.objects.filter(pk=pk).exists()
    entry = AuditLog.objects.get(action="warehouses.policy.deleted", object_id=pk)
    assert entry.changes["before"]["min_qty"] is not None


def test_an_inactive_item_cannot_get_a_new_policy(actor, warehouse, item):
    from apps.masterdata import services as md

    md.set_item_active(actor, item, False)
    with pytest.raises(ValidationFailed):
        wh.create_item_policy(actor, warehouse, {"item": item.pk})


# ---------------------------------------------------------------- type rules
def test_type_rules_one_per_type_and_warehouse_and_changeable(actor, warehouse, item_type):
    rule = wh.create_type_rule(actor, warehouse, {"item_type": item_type.pk})
    assert rule.is_allowed
    with pytest.raises(ConflictError) as dup:
        wh.create_type_rule(actor, warehouse, {"item_type": item_type.pk})
    assert dup.value.code == "duplicate_rule"
    assert not wh.update_type_rule(actor, rule, {"is_allowed": False}).is_allowed
    wh.delete_type_rule(actor, rule)
    assert not ItemTypeWarehouseRule.objects.exists()
    assert AuditLog.objects.filter(action="warehouses.type_rule.deleted").exists()


# ---------------------------------------------------------------- who may
def test_changing_policies_needs_the_permission_in_the_warehouse(two_orgs, org, warehouse, make_warehouse, item):
    other = make_warehouse("WH-B")
    user = two_orgs.new_user()
    grant(user, org, [VIEW, POLICY], "WAREHOUSES", default_warehouses=[warehouse.pk])
    wh.create_item_policy(user, warehouse, {"item": item.pk})
    with pytest.raises(PermissionDeniedError) as outside:
        wh.create_item_policy(user, other, {"item": item.pk})
    assert outside.value.code == "scope_too_narrow"
    viewer = two_orgs.new_user()
    grant(viewer, org, [VIEW], "ORGANIZATION")
    with pytest.raises(PermissionDeniedError):
        wh.create_item_policy(viewer, warehouse, {"item": item.pk})


# ---------------------------------------------------------------- API
def test_policy_endpoints(two_orgs, warehouse, item, make_location):
    client = two_orgs.a.client
    shelf = make_location(warehouse, "S1")
    body = {"item": str(item.pk), "warehouse": str(warehouse.pk), "min_qty": "5", "max_qty": "50", "abc_class": "B",
            "default_location": str(shelf.pk)}  # fmt: skip
    made = client.post(reverse("item-warehouse-policy-list"), body, format="json")
    assert made.status_code == 201, made.content
    row = made.json()
    assert row["item_code"] == item.code and row["warehouse_code"] == "WH-A" and row["default_location_code"] == "S1"
    detail = reverse("item-warehouse-policy-detail", kwargs={"pk": row["id"]})
    assert client.get(detail).status_code == 200
    assert (
        client.patch(detail, {"is_allowed": False, "reorder_point": "9"}, format="json").json()["is_allowed"] is False
    )
    listed = client.get(reverse("item-warehouse-policy-list"), {"warehouse": str(warehouse.pk), "is_allowed": "false"})
    assert [r["id"] for r in listed.json()["results"]] == [row["id"]]
    found = client.get(reverse("item-warehouse-policy-list"), {"search": item.code})
    assert found.json()["count"] == 1
    assert client.delete(detail).status_code == 204 and client.get(detail).status_code == 404


def test_policy_endpoints_refuse_bad_input(two_orgs, warehouse, item):
    client = two_orgs.a.client
    url = reverse("item-warehouse-policy-list")
    base = {"item": str(item.pk), "warehouse": str(warehouse.pk)}
    assert client.post(url, {"warehouse": str(warehouse.pk)}, format="json").status_code == 400  # no item
    assert client.post(url, {**base, "min_qty": "-1"}, format="json").status_code == 400
    assert client.post(url, {**base, "min_qty": "9", "max_qty": "3"}, format="json").status_code == 400
    assert client.post(url, {**base, "abc_class": "Q"}, format="json").status_code == 400
    assert client.post(url, {**base, "item": "nope"}, format="json").status_code == 400
    assert client.post(url, base, format="json").status_code == 201
    assert client.post(url, base, format="json").status_code == 409


def test_policy_endpoints_without_the_permission(two_orgs, org, warehouse, item):
    policy = wh.create_item_policy(two_orgs.a.user, warehouse, {"item": item.pk})
    viewer = two_orgs.with_permissions(org, [VIEW])
    body = {"item": str(item.pk), "warehouse": str(warehouse.pk)}
    assert viewer.get(reverse("item-warehouse-policy-list")).status_code == 200  # reading is the view permission
    assert viewer.post(reverse("item-warehouse-policy-list"), body, format="json").status_code == 403
    detail = reverse("item-warehouse-policy-detail", kwargs={"pk": policy.pk})
    assert viewer.patch(detail, {"is_allowed": False}, format="json").status_code == 403
    assert viewer.delete(detail).status_code == 403
    assert two_orgs.nobody(org).get(reverse("item-warehouse-policy-list")).status_code == 403


def test_policies_of_other_warehouses_are_not_found(two_orgs, org, warehouse, make_warehouse, item):
    other = make_warehouse("WH-B")
    theirs = wh.create_item_policy(two_orgs.a.user, other, {"item": item.pk})
    user = two_orgs.new_user()
    grant(user, org, [VIEW, POLICY], "WAREHOUSES", default_warehouses=[warehouse.pk])
    client = client_for(user, org)
    assert client.get(reverse("item-warehouse-policy-list")).json()["count"] == 0
    detail = reverse("item-warehouse-policy-detail", kwargs={"pk": theirs.pk})
    assert client.get(detail).status_code == 404
    assert client.patch(detail, {"is_allowed": False}, format="json").status_code == 404
    assert client.delete(detail).status_code == 404
    body = {"item": str(item.pk), "warehouse": str(other.pk)}
    assert client.post(reverse("item-warehouse-policy-list"), body, format="json").status_code == 404
    assert (
        client.post(
            reverse("item-warehouse-policy-list"), {**body, "warehouse": str(warehouse.pk)}, format="json"
        ).status_code
        == 201
    )


def test_type_rule_endpoints(two_orgs, org, warehouse, item_type, make_warehouse):
    client = two_orgs.a.client
    url = reverse("type-rule-list")
    body = {"item_type": str(item_type.pk), "warehouse": str(warehouse.pk), "is_allowed": False}
    made = client.post(url, body, format="json")
    assert (
        made.status_code == 201 and made.json()["item_type_code"] == "CONSUMABLE" and made.json()["is_allowed"] is False
    )
    detail = reverse("type-rule-detail", kwargs={"pk": made.json()["id"]})
    assert client.get(detail).status_code == 200
    assert client.patch(detail, {"is_allowed": True}, format="json").json()["is_allowed"] is True
    assert client.get(url, {"warehouse": str(warehouse.pk)}).json()["count"] == 1
    assert client.post(url, body, format="json").status_code == 409
    assert client.post(url, {**body, "item_type": "bad"}, format="json").status_code == 400
    assert client.patch(detail, {"is_allowed": "maybe"}, format="json").status_code == 400
    viewer = two_orgs.with_permissions(org, [VIEW])
    assert viewer.get(url).status_code == 200
    assert viewer.post(url, body, format="json").status_code == 403
    assert viewer.delete(detail).status_code == 403
    assert two_orgs.nobody(org).get(url).status_code == 403
    scoped = two_orgs.new_user()
    grant(scoped, org, [VIEW, POLICY], "WAREHOUSES", default_warehouses=[make_warehouse("WH-B").pk])
    other = client_for(scoped, org)
    assert other.get(detail).status_code == 404
    assert other.post(url, {**body, "item_type": str(item_type.pk)}, format="json").status_code == 404
    assert client.delete(detail).status_code == 204
