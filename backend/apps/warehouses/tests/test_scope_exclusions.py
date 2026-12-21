"""CR-104: a unit scope with warehouses added to it and taken out of it."""

from __future__ import annotations

import pytest

from apps.warehouses import services as wh
from core.common.exceptions import PermissionDeniedError, ValidationFailed
from core.organizations.tests.fixtures import client_for, grant
from core.rbac import selectors, services

pytestmark = pytest.mark.django_db

VIEW = "warehouses.warehouse.view"
EDIT = "warehouses.warehouse.edit"


@pytest.fixture
def staff(two_orgs, org):
    user = two_orgs.new_user(username="keeper")
    grant(user, org, [], "NONE")
    return user


@pytest.fixture
def role(org):
    data = {"code": "KEEPER", "name_en": "Keeper", "default_scope_type": "NONE", "permissions": [VIEW, EDIT]}
    return services.create_role(None, org, data)


@pytest.fixture
def places(make_warehouse, make_unit):
    ho, ctg = make_unit("HO", "Head Office"), make_unit("CTG", "Chattogram")
    a, b = make_warehouse("WH-A", org_unit=ho.pk), make_warehouse("WH-B", org_unit=ho.pk)
    return a, b, make_warehouse("WH-C", org_unit=ctg.pk), ho


def assign(actor, org, user, role, unit, **body):
    data = {"user": user.pk, "role": role.pk, "scope_mode": "ORG_UNIT", "org_unit": unit.pk, **body}
    return services.assign_role(actor, org, data)


def reached(user, org):
    return selectors.effective_scope(user, org, VIEW).warehouse_ids


def test_an_added_warehouse_is_reached_and_an_excluded_one_never_is(actor, org, staff, role, places):
    a, b, c, ho = places
    assign(actor, org, staff, role, ho, extra_warehouses=[c.pk], excluded_warehouses=[b.pk])
    assert reached(staff, org) == {a.pk, c.pk}
    later = wh.create_warehouse(actor, org, {"code": "WH-N", "name_en": "New", "org_unit": ho.pk})
    assert reached(staff, org) == {a.pk, c.pk, later.pk}


def test_an_excluded_warehouse_is_hidden_and_cannot_be_changed(actor, org, staff, role, places):
    a, b, _c, ho = places
    assign(actor, org, staff, role, ho, excluded_warehouses=[b.pk])
    client = client_for(staff, org)
    listed = client.get("/api/v1/warehouses/").json()["results"]
    assert [row["code"] for row in listed] == ["WH-A"]
    assert client.get(f"/api/v1/warehouses/{b.pk}/").status_code == 404
    with pytest.raises(PermissionDeniedError):  # though the warehouse is in the unit the role covers
        wh.update_warehouse(staff, b, {"name_en": "Mine now"})
    assert wh.update_warehouse(staff, a, {"name_en": "Renamed"}).name_en == "Renamed"


def test_the_team_of_a_warehouse_follows_additions_and_exclusions(actor, org, staff, role, places):
    _a, b, c, ho = places
    assign(actor, org, staff, role, ho, extra_warehouses=[c.pk], excluded_warehouses=[b.pk])

    def team(warehouse):
        rows = selectors.assignments_reaching_warehouse(org, warehouse.pk, org_unit_id=warehouse.org_unit_id)
        return {row.user_id for row in rows if row.role_id == role.pk}

    assert team(c) == {staff.pk}
    assert team(b) == set()


def test_another_assignment_can_still_reach_an_excluded_warehouse(actor, org, staff, role, places):
    _a, b, _c, ho = places
    assign(actor, org, staff, role, ho, excluded_warehouses=[b.pk])
    services.assign_role(
        actor, org, {"user": staff.pk, "role": role.pk, "scope_mode": "WAREHOUSES", "warehouses": [b.pk]}
    )
    assert b.pk in reached(staff, org)


def test_the_lists_are_kept_changed_and_dropped_with_the_mode(actor, org, staff, role, places):
    a, b, c, ho = places
    held = assign(actor, org, staff, role, ho, extra_warehouses=[c.pk], excluded_warehouses=[b.pk])
    services.update_assignment(actor, held, {"reason": "kept"})
    services.update_assignment(actor, held, {"excluded_warehouses": [a.pk]})
    assert reached(staff, org) == {b.pk, c.pk}
    services.update_assignment(actor, held, {"scope_mode": "WAREHOUSES", "warehouses": [a.pk]})
    assert reached(staff, org) == {a.pk}
    assert not selectors.assignment_excluded_ids(selectors.assignments(org).get(pk=held.pk))


@pytest.mark.parametrize("name", ["extra_warehouses", "excluded_warehouses"])
def test_the_lists_only_fit_a_unit_scope(actor, org, staff, role, places, name):
    a = places[0]
    data = {"user": staff.pk, "role": role.pk, "scope_mode": "ORGANIZATION", name: [a.pk]}
    with pytest.raises(ValidationFailed):
        services.assign_role(actor, org, data)


def test_bad_lists_are_refused(actor, org, staff, role, places, two_orgs):
    a, _b, _c, ho = places
    with pytest.raises(ValidationFailed):
        assign(actor, org, staff, role, ho, extra_warehouses=[a.pk], excluded_warehouses=[a.pk])
    foreign = wh.create_warehouse(None, two_orgs.b.organization, {"code": "X", "name_en": "Other"})
    with pytest.raises(ValidationFailed):
        assign(actor, org, staff, role, ho, extra_warehouses=[foreign.pk])


def test_nobody_adds_a_warehouse_they_do_not_reach(org, staff, places, two_orgs):
    _a, _b, c, ho = places
    granter = two_orgs.new_user(username="granter")
    grant(granter, org, ["rbac.assignment.manage", VIEW], "ORG_UNIT", default_org_unit=ho.pk)
    keeper = services.create_role(None, org, {"code": "SEE", "name_en": "See", "permissions": [VIEW]})
    with pytest.raises(PermissionDeniedError):
        assign(granter, org, staff, keeper, ho, extra_warehouses=[c.pk])
    assign(granter, org, staff, keeper, ho)


def test_the_api_takes_and_returns_the_lists(actor, org, two_orgs, staff, role, places):
    _a, b, c, ho = places
    body = {
        "user": str(staff.pk), "role": str(role.pk), "scope_mode": "ORG_UNIT", "org_unit": str(ho.pk),
        "extra_warehouses": [str(c.pk)], "excluded_warehouses": [str(b.pk)],
    }  # fmt: skip
    response = two_orgs.a.client.post("/api/v1/role-assignments/", body, format="json")
    assert response.status_code == 201, response.content
    answer = response.json()
    assert [x["code"] for x in answer["extra_warehouses"]] == ["WH-C"]
    assert [x["code"] for x in answer["excluded_warehouses"]] == ["WH-B"]
    assert answer["warehouses"] == []
