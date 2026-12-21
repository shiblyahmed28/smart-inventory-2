"""Warehouse scope (4.2): what a permission reaches when it is given by a warehouse list, by an organization unit, or by
a role's default list; the can't-grant guard with warehouse lists; and the API narrowing to the caller's warehouses."""

from __future__ import annotations

import pytest
from django.urls import reverse

from apps.warehouses import services as wh
from core.audit.models import AuditLog
from core.common.exceptions import PermissionDeniedError, ValidationFailed
from core.organizations.tests.fixtures import client_for, grant
from core.rbac import selectors, services
from core.rbac.models import Role, RoleAssignment, RoleAssignmentWarehouse

pytestmark = pytest.mark.django_db

VIEW = "warehouses.warehouse.view"
MANAGE = "warehouses.location.manage"
ASSIGN = "rbac.assignment.manage"


@pytest.fixture
def staff(two_orgs, org):
    """A member of the organization, to be given roles."""
    user = two_orgs.new_user(username="keeper")
    grant(user, org, [], "NONE")  # a member with an empty role: membership only
    return user


@pytest.fixture
def role(org):
    return services.create_role(
        None, org, {"code": "KEEPER", "name_en": "Keeper", "default_scope_type": "WAREHOUSES", "permissions": [VIEW]}
    )


@pytest.fixture
def three(make_warehouse, make_unit):
    """Warehouses A and B under unit HO, C under unit CTG."""
    ho, ctg = make_unit("HO", "Head Office"), make_unit("CTG", "Chattogram")
    return (
        make_warehouse("WH-A", org_unit=ho.pk),
        make_warehouse("WH-B", org_unit=ho.pk),
        make_warehouse("WH-C", org_unit=ctg.pk),
        ho,
        ctg,
    )


def assign(actor, org, user, role, **body):
    return services.assign_role(actor, org, {"user": user.pk, "role": role.pk, **body})


# ---------------------------------------------------------------- what a scope reaches
def test_a_warehouse_list_is_the_scope(actor, org, staff, role, three):
    a, b, _c, _ho, _ctg = three
    assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[a.pk, b.pk])
    scope = selectors.effective_scope(staff, org, VIEW)
    assert scope.granted and not scope.everything
    assert scope.warehouse_ids == {a.pk, b.pk} and scope.org_unit_ids == frozenset()


def test_an_org_unit_scope_reaches_the_warehouses_of_the_unit_and_its_subtree(
    actor, org, staff, role, three, make_unit
):
    a, b, c, ho, ctg = three
    child = make_unit("HO-ANNEX", "Annex", parent=ho)
    annex = wh.create_warehouse(actor, org, {"code": "WH-D", "name_en": "Annex store", "org_unit": child.pk})
    assign(actor, org, staff, role, scope_mode="ORG_UNIT", org_unit=ho.pk)
    assert selectors.effective_scope(staff, org, VIEW).warehouse_ids == {a.pk, b.pk, annex.pk}
    assert c.pk not in selectors.effective_scope(staff, org, VIEW).warehouse_ids and ctg


def test_a_warehouse_added_later_to_a_unit_is_in_the_scope_of_that_unit(actor, org, staff, role, three):
    _a, _b, _c, ho, _ctg = three
    assign(actor, org, staff, role, scope_mode="ORG_UNIT", org_unit=ho.pk)
    before = selectors.effective_scope(staff, org, VIEW).warehouse_ids  # cached now
    later = wh.create_warehouse(actor, org, {"code": "WH-NEW", "name_en": "New", "org_unit": ho.pk})
    assert selectors.effective_scope(staff, org, VIEW).warehouse_ids == before | {later.pk}


def test_a_warehouse_moved_to_another_unit_follows_the_unit(actor, org, staff, role, three):
    a, _b, _c, ho, ctg = three
    assign(actor, org, staff, role, scope_mode="ORG_UNIT", org_unit=ho.pk)
    assert a.pk in selectors.effective_scope(staff, org, VIEW).warehouse_ids
    wh.update_warehouse(actor, a, {"org_unit": ctg.pk})
    assert a.pk not in selectors.effective_scope(staff, org, VIEW).warehouse_ids
    wh.update_warehouse(actor, a, {"org_unit": ho.pk})
    assert a.pk in selectors.effective_scope(staff, org, VIEW).warehouse_ids


def test_a_role_default_list_is_the_scope_of_an_inherit_assignment(actor, org, staff, three):
    a, _b, c, _ho, _ctg = three
    listed = services.create_role(
        None, org,
        {"code": "LISTED", "name_en": "Listed", "default_scope_type": "WAREHOUSES", "permissions": [VIEW],
         "default_warehouses": [a.pk, c.pk]},
    )  # fmt: skip
    assign(actor, org, staff, listed)
    assert selectors.effective_scope(staff, org, VIEW).warehouse_ids == {a.pk, c.pk}
    services.update_role(actor, listed, {"default_warehouses": [c.pk]})
    assert selectors.effective_scope(staff, org, VIEW).warehouse_ids == {c.pk}  # the next request sees it


def test_scopes_of_several_assignments_are_united(actor, org, staff, role, three):
    a, _b, c, ho, _ctg = three
    assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[c.pk])
    other = services.create_role(
        None, org, {"code": "OTHER", "name_en": "Other", "default_scope_type": "ORG_UNIT", "permissions": [VIEW]}
    )
    assign(actor, org, staff, other, scope_mode="ORG_UNIT", org_unit=ho.pk)
    assert selectors.effective_scope(staff, org, VIEW).warehouse_ids >= {a.pk, c.pk}


def test_a_deactivated_warehouse_stays_in_reach(actor, org, staff, role, three):
    a, _b, _c, _ho, _ctg = three
    assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[a.pk])
    wh.set_warehouse_active(actor, a, False)
    assert a.pk in selectors.effective_scope(staff, org, VIEW).warehouse_ids  # history stays readable


def test_revoking_takes_effect_on_the_next_call(actor, org, staff, role, three):
    a, *_ = three
    assignment = assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[a.pk])
    assert selectors.effective_scope(staff, org, VIEW).granted
    services.revoke_assignment(actor, assignment)
    assert not selectors.effective_scope(staff, org, VIEW).granted


# ---------------------------------------------------------------- assigning
def test_a_warehouses_assignment_needs_a_list_and_no_other_mode_takes_one(actor, org, staff, role, three, two_orgs):
    a, *_ = three
    with pytest.raises(ValidationFailed) as none:
        assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[])
    assert none.value.details[0]["field"] == "warehouses" and none.value.details[0]["code"] == "required"
    with pytest.raises(ValidationFailed):
        assign(actor, org, staff, role, scope_mode="ORGANIZATION", warehouses=[a.pk])
    foreign = wh.create_warehouse(two_orgs.b.user, two_orgs.b.organization, {"code": "WH-X", "name_en": "Foreign"})
    with pytest.raises(ValidationFailed) as other_org:
        assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[foreign.pk])
    assert other_org.value.details[0]["code"] == "not_found"  # another organization's warehouse does not exist here
    with pytest.raises(ValidationFailed):
        assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=["not-a-uuid"])


def test_a_role_list_only_fits_a_warehouses_role(actor, org, three):
    a, *_ = three
    with pytest.raises(ValidationFailed):
        services.create_role(
            None, org,
            {"code": "BAD", "name_en": "Bad", "default_scope_type": "ORGANIZATION", "default_warehouses": [a.pk]},
        )  # fmt: skip


def test_changing_the_list_the_mode_and_the_audit_trail(actor, org, staff, role, three):
    a, b, _c, ho, _ctg = three
    assignment = assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[a.pk])
    services.update_assignment(actor, assignment, {"warehouses": [a.pk, b.pk]})
    assert selectors.assignment_warehouse_ids(assignment) == {a.pk, b.pk}
    entry = AuditLog.objects.filter(action="rbac.assignment.updated", object_id=assignment.pk).latest("at")
    assert entry.changes["before"]["warehouses"] == ["WH-A"]  # codes, not ids
    assert entry.changes["after"]["warehouses"] == ["WH-A", "WH-B"]
    services.update_assignment(actor, assignment, {"scope_mode": "ORG_UNIT", "org_unit": ho.pk})
    assert RoleAssignmentWarehouse.objects.filter(assignment=assignment).count() == 0  # the old list is gone
    with pytest.raises(ValidationFailed):  # back to WAREHOUSES needs a list again
        services.update_assignment(actor, assignment, {"scope_mode": "WAREHOUSES"})


def test_updating_dates_keeps_the_list(actor, org, staff, role, three):
    a, *_ = three
    assignment = assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[a.pk])
    services.update_assignment(actor, assignment, {"reason": "covering"})
    assert selectors.assignment_warehouse_ids(assignment) == {a.pk}


def test_the_same_user_role_and_dates_cannot_hold_two_lists(actor, org, staff, role, three):
    a, b, *_ = three
    assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[a.pk])
    with pytest.raises(Exception) as dup:
        assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[b.pk])
    assert getattr(dup.value, "status_code", None) == 409


# ---------------------------------------------------------------- the can't-grant guard
@pytest.fixture
def lead(two_orgs, org, three):
    """A user who may grant the keeper role (view) in WH-A only, and one who may do so for the Head Office unit."""
    a, _b, _c, ho, _ctg = three
    unit_lead = two_orgs.new_user(username="unit_lead")
    grant(unit_lead, org, [VIEW, ASSIGN], "ORG_UNIT", default_org_unit=ho.pk)
    a_lead = two_orgs.new_user(username="a_lead")
    grant(a_lead, org, [VIEW, ASSIGN], "WAREHOUSES", default_warehouses=[a.pk])
    return a_lead, unit_lead


def test_nobody_grants_a_warehouse_they_do_not_reach(actor, org, staff, role, three, lead, two_orgs):
    a, b, c, _ho, _ctg = three
    a_lead, unit_lead = lead
    assign(a_lead, org, staff, role, scope_mode="WAREHOUSES", warehouses=[a.pk])  # inside their list
    for target in ([a.pk, b.pk], [c.pk]):
        with pytest.raises(PermissionDeniedError) as refused:
            assign(a_lead, org, staff, role, scope_mode="WAREHOUSES", warehouses=target)
        assert refused.value.code == "cannot_grant"
    second = two_orgs.new_user(username="second")
    grant(second, org, [], "NONE")
    assign(unit_lead, org, second, role, scope_mode="WAREHOUSES", warehouses=[b.pk])  # B is under Head Office
    with pytest.raises(PermissionDeniedError) as outside:
        assign(unit_lead, org, second, role, scope_mode="WAREHOUSES", warehouses=[c.pk])
    assert outside.value.code == "cannot_grant"


def test_a_unit_lead_may_grant_the_unit_scope_but_a_warehouse_lead_may_not(org, staff, role, three, lead):
    _a, _b, _c, ho, _ctg = three
    a_lead, unit_lead = lead
    assign(unit_lead, org, staff, role, scope_mode="ORG_UNIT", org_unit=ho.pk)
    with pytest.raises(PermissionDeniedError):
        assign(a_lead, org, staff, role, scope_mode="ORG_UNIT", org_unit=ho.pk)  # the unit also holds B


def test_editing_a_role_list_needs_the_reach_too(actor, org, three, lead):
    a, b, *_ = three
    a_lead, _unit_lead = lead
    listed = services.create_role(
        None, org, {"code": "L2", "name_en": "L2", "default_scope_type": "WAREHOUSES", "permissions": [VIEW]}
    )
    with pytest.raises(PermissionDeniedError):
        services.update_role(a_lead, listed, {"default_warehouses": [a.pk, b.pk]})
    services.update_role(a_lead, listed, {"default_warehouses": [a.pk]})
    assert selectors.role_warehouse_ids(listed) == {a.pk}


def test_notification_recipients_follow_warehouse_lists_and_units(actor, org, staff, role, three, two_orgs):
    a, b, c, ho, _ctg = three
    other = two_orgs.new_user(username="unit_person")
    grant(other, org, [], "NONE")
    assign(actor, org, staff, role, scope_mode="WAREHOUSES", warehouses=[b.pk])
    assign(actor, org, other, role, scope_mode="ORG_UNIT", org_unit=ho.pk)
    recipients = selectors.user_ids_with_role_in_scope(org.pk, {"KEEPER"}, warehouse_id=b.pk)
    assert recipients == {staff.pk, other.pk}
    assert selectors.user_ids_with_role_in_scope(org.pk, {"KEEPER"}, warehouse_id=c.pk) == set()
    assert a  # A is only in the unit's reach


# ---------------------------------------------------------------- the API narrows to the caller's warehouses
def scoped_client(two_orgs, org, warehouses, codes=(VIEW, MANAGE)):
    user = two_orgs.new_user()
    grant(user, org, list(codes), "WAREHOUSES", default_warehouses=[w.pk for w in warehouses])
    return client_for(user, org)


def test_the_list_and_the_detail_are_limited_to_the_warehouses_in_scope(two_orgs, org, three):
    a, b, _c, _ho, _ctg = three
    client = scoped_client(two_orgs, org, [a])
    listed = client.get(reverse("warehouse-list")).json()["results"]
    assert [w["code"] for w in listed] == ["WH-A"]
    assert client.get(reverse("warehouse-detail", kwargs={"pk": a.pk})).status_code == 200
    assert client.get(reverse("warehouse-detail", kwargs={"pk": b.pk})).status_code == 404
    assert client.get(reverse("warehouse-locations", kwargs={"pk": b.pk})).status_code == 404


def test_locations_follow_their_warehouse(two_orgs, org, three, make_location):
    a, b, *_ = three
    zone_a, zone_b = make_location(a, "ZA"), make_location(b, "ZB")
    client = scoped_client(two_orgs, org, [a])
    codes = {row["full_code"] for row in client.get(reverse("location-list")).json()["results"]}
    assert "ZA" in codes and "ZB" not in codes
    assert client.get(reverse("location-detail", kwargs={"pk": zone_b.pk})).status_code == 404
    assert (
        client.patch(reverse("location-detail", kwargs={"pk": zone_b.pk}), {"name_en": "x"}, format="json").status_code
        == 404
    )
    made = client.post(reverse("location-list"), {"warehouse": str(a.pk), "code": "N1"}, format="json")
    assert made.status_code == 201
    assert (
        client.post(reverse("location-list"), {"warehouse": str(b.pk), "code": "N1"}, format="json").status_code == 404
    )
    assert (
        client.post(
            reverse("location-bulk"), {"warehouse": str(b.pk), "levels": [{"codes": ["X"]}]}, format="json"
        ).status_code
        == 404
    )
    assert zone_a


def test_a_warehouse_lead_cannot_create_or_move_a_warehouse(two_orgs, org, three, make_unit):
    a, *_ = three
    client = scoped_client(two_orgs, org, [a], codes=(VIEW, "warehouses.warehouse.create", "warehouses.warehouse.edit"))
    unit = make_unit("OTHER", "Other")
    body = {"code": "WH-Z", "name_en": "Z", "org_unit": str(unit.pk)}
    assert client.post(reverse("warehouse-list"), body, format="json").status_code == 400  # the unit is out of reach
    assert (
        client.patch(
            reverse("warehouse-detail", kwargs={"pk": a.pk}), {"org_unit": str(unit.pk)}, format="json"
        ).status_code
        == 400
    )
    assert (
        client.patch(
            reverse("warehouse-detail", kwargs={"pk": a.pk}), {"name_en": "Renamed"}, format="json"
        ).status_code
        == 200
    )


def test_an_org_unit_lead_sees_a_warehouse_the_moment_it_is_made_in_the_unit(two_orgs, org, three, actor):
    a, b, c, ho, _ctg = three
    user = two_orgs.new_user()
    grant(user, org, [VIEW, "warehouses.warehouse.create"], "ORG_UNIT", default_org_unit=ho.pk)
    client = client_for(user, org)
    assert {w["code"] for w in client.get(reverse("warehouse-list")).json()["results"]} == {"WH-A", "WH-B"}
    made = client.post(
        reverse("warehouse-list"), {"code": "WH-N", "name_en": "N", "org_unit": str(ho.pk)}, format="json"
    )
    assert made.status_code == 201
    assert {w["code"] for w in client.get(reverse("warehouse-list")).json()["results"]} == {"WH-A", "WH-B", "WH-N"}
    assert c and a and b


def test_the_assignment_api_takes_and_returns_the_warehouses(two_orgs, org, staff, role, three):
    a, b, *_ = three
    client = two_orgs.a.client
    body = {
        "user": str(staff.pk),
        "role": str(role.pk),
        "scope_mode": "WAREHOUSES",
        "warehouses": [str(a.pk), str(b.pk)],
    }
    made = client.post(reverse("role-assignment-list"), body, format="json")
    assert made.status_code == 201, made.content
    assert made.json()["warehouses"] == [{"id": str(a.pk), "code": "WH-A"}, {"id": str(b.pk), "code": "WH-B"}]
    bad = client.post(reverse("role-assignment-list"), {**body, "role": str(role.pk), "warehouses": []}, format="json")
    assert bad.status_code in (400, 409)
    detail = reverse("role-assignment-detail", kwargs={"pk": made.json()["id"]})
    changed = client.patch(detail, {"warehouses": [str(b.pk)]}, format="json")
    assert changed.status_code == 200 and [w["code"] for w in changed.json()["warehouses"]] == ["WH-B"]
    assert RoleAssignment.objects.get(pk=made.json()["id"]).warehouse_links.count() == 1
    assert Role.objects.get(pk=role.pk)


def test_the_role_api_takes_and_returns_the_default_list(two_orgs, org, three):
    a, *_ = three
    client = two_orgs.a.client
    made = client.post(
        reverse("role-list"),
        {"code": "LISTED2", "name_en": "Listed", "default_scope_type": "WAREHOUSES", "default_warehouses": [str(a.pk)],
         "permissions": [VIEW]},
        format="json",
    )  # fmt: skip
    assert made.status_code == 201, made.content
    assert made.json()["default_warehouses"] == [str(a.pk)]
    shown = client.get(reverse("role-detail", kwargs={"pk": made.json()["id"]})).json()
    assert shown["default_warehouses"] == [str(a.pk)]
