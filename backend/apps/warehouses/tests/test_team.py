"""The warehouse team (4.2): read from the role assignments, grouped by role."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.warehouses import selectors
from core.organizations.tests.fixtures import client_for, grant
from core.rbac import services
from core.rbac.models import RoleAssignment

pytestmark = pytest.mark.django_db

VIEW = "warehouses.warehouse.view"


@pytest.fixture
def roles(org):
    def role(code, scope="WAREHOUSES"):
        return services.create_role(
            None, org, {"code": code, "name_en": code.title(), "default_scope_type": scope, "permissions": [VIEW]}
        )

    return role("KEEPER"), role("SUPERVISOR"), role("ADMINISH", "ORGANIZATION")


@pytest.fixture
def unit(make_unit):
    return make_unit("HO", "Head Office")


@pytest.fixture
def wh_a(make_warehouse, unit):
    return make_warehouse("WH-A", org_unit=unit.pk)


@pytest.fixture
def wh_b(make_warehouse):
    return make_warehouse("WH-B")


def member(two_orgs, org, name):
    user = two_orgs.new_user(username=name, display_name=name.title())
    grant(user, org, [], "NONE")
    return user


def test_the_team_is_grouped_by_role_and_follows_the_scopes(actor, org, two_orgs, roles, wh_a, wh_b, unit):
    keeper, supervisor, _admin = roles
    abul, moinal, sumi, nazrul = (member(two_orgs, org, n) for n in ("abul", "moinal", "sumi", "nazrul"))
    for user in (abul, moinal):
        services.assign_role(
            actor, org, {"user": user.pk, "role": keeper.pk, "scope_mode": "WAREHOUSES", "warehouses": [wh_a.pk]}
        )
    services.assign_role(
        actor,
        org,
        {"user": sumi.pk, "role": supervisor.pk, "scope_mode": "WAREHOUSES", "warehouses": [wh_a.pk, wh_b.pk]},
    )
    services.assign_role(
        actor, org, {"user": nazrul.pk, "role": keeper.pk, "scope_mode": "ORG_UNIT", "org_unit": unit.pk}
    )
    team = selectors.team(org, wh_a)
    by_role = {g["role"]["code"]: [m["username"] for m in g["members"]] for g in team}
    assert by_role == {"KEEPER": ["abul", "moinal", "nazrul"], "SUPERVISOR": ["sumi"]}
    assert {g["role"]["code"]: [m["username"] for m in g["members"]] for g in selectors.team(org, wh_b)} == {
        "SUPERVISOR": ["sumi"]
    }
    member_row = team[0]["members"][0]
    assert member_row["display_name"] == "Abul" and member_row["scope_mode"] == "WAREHOUSES"


def test_whole_organization_holders_are_listed_only_when_asked(actor, org, two_orgs, roles, wh_a):
    _keeper, _supervisor, admin = roles
    boss = member(two_orgs, org, "boss")
    services.assign_role(actor, org, {"user": boss.pk, "role": admin.pk, "scope_mode": "ORGANIZATION"})
    assert selectors.team(org, wh_a) == []
    wide = selectors.team(org, wh_a, include_organization_wide=True)
    assert [m["username"] for m in wide[0]["members"]] == ["boss"]


def test_revoked_expired_and_future_assignments_and_inactive_people_are_not_on_the_team(
    actor, org, two_orgs, roles, wh_a
):
    keeper, *_ = roles
    today = timezone.localdate()
    people = {n: member(two_orgs, org, n) for n in ("revoked", "expired", "future", "inactive", "current")}
    made = {}
    for name, user in people.items():
        dates = {
            "expired": {"valid_to": today - timedelta(days=1)},
            "future": {"valid_from": today + timedelta(days=1)},
        }
        made[name] = services.assign_role(
            actor, org,
            {
                "user": user.pk, "role": keeper.pk, "scope_mode": "WAREHOUSES", "warehouses": [wh_a.pk],
                **dates.get(name, {}),
            },
        )  # fmt: skip
    services.revoke_assignment(actor, made["revoked"])
    people["inactive"].is_active = False
    people["inactive"].save()
    assert [m["username"] for g in selectors.team(org, wh_a) for m in g["members"]] == ["current"]
    assert RoleAssignment.objects.filter(is_active=True).count() >= 4


def test_a_deactivated_role_has_no_team(actor, org, two_orgs, roles, wh_a):
    keeper, *_ = roles
    services.assign_role(
        actor,
        org,
        {
            "user": member(two_orgs, org, "abul").pk,
            "role": keeper.pk,
            "scope_mode": "WAREHOUSES",
            "warehouses": [wh_a.pk],
        },
    )
    services.set_role_active(actor, keeper, False)
    assert selectors.team(org, wh_a) == []


def test_team_endpoint(two_orgs, org, actor, roles, wh_a, wh_b):
    keeper, *_ = roles
    services.assign_role(
        actor,
        org,
        {
            "user": member(two_orgs, org, "abul").pk,
            "role": keeper.pk,
            "scope_mode": "WAREHOUSES",
            "warehouses": [wh_a.pk],
        },
    )
    url = reverse("warehouse-team", kwargs={"pk": wh_a.pk})
    body = two_orgs.a.client.get(url)
    assert body.status_code == 200
    group = body.json()[0]
    assert group["role"]["code"] == "KEEPER" and group["members"][0]["username"] == "abul"
    assert two_orgs.a.client.get(url, {"include_organization_wide": "1"}).status_code == 200
    assert two_orgs.nobody(org).get(url).status_code == 403
    scoped = two_orgs.new_user()
    grant(scoped, org, [VIEW], "WAREHOUSES", default_warehouses=[wh_b.pk])
    assert client_for(scoped, org).get(url).status_code == 404  # WH-A is outside their list
    assert client_for(scoped, org).get(reverse("warehouse-team", kwargs={"pk": wh_b.pk})).status_code == 200
    assert (
        two_orgs.a.client.get(
            reverse("warehouse-team", kwargs={"pk": "00000000-0000-0000-0000-000000000000"})
        ).status_code
        == 404
    )


@pytest.mark.parametrize("flag", ["include_organization_wide"])
def test_team_flag_must_be_a_yes_or_no(two_orgs, wh_a, flag):
    url = reverse("warehouse-team", kwargs={"pk": wh_a.pk})
    for good in ("1", "0", "true", "false", "TRUE", ""):
        assert two_orgs.a.client.get(url, {flag: good}).status_code == 200, good
    bad = two_orgs.a.client.get(url, {flag: "garbage"})
    assert bad.status_code == 400
    assert bad.json()["error"]["details"][0]["field"] == flag


def test_location_tree_flag_must_be_a_yes_or_no(two_orgs, wh_a):
    url = reverse("warehouse-locations", kwargs={"pk": wh_a.pk})
    assert two_orgs.a.client.get(url, {"include_inactive": "1"}).status_code == 200
    bad = two_orgs.a.client.get(url, {"include_inactive": "maybe"})
    assert bad.status_code == 400
    assert bad.json()["error"]["details"][0]["field"] == "include_inactive"


# ---------------------------------------------------------------- review of phase 4 (S1)
def _unit_assignments(actor, org, two_orgs, role, units, count, prefix):
    """`count` people, each holding the role for one of the units (round robin)."""
    for number in range(count):
        user = member(two_orgs, org, f"{prefix}{number}")
        scope = {"user": user.pk, "role": role.pk, "scope_mode": "ORG_UNIT", "org_unit": units[number % len(units)].pk}
        services.assign_role(actor, org, scope)


def test_the_team_costs_the_same_number_of_queries_for_3_and_for_30_unit_assignments(
    actor, org, two_orgs, roles, make_unit, make_warehouse
):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    keeper, *_ = roles
    head = make_unit("HQ", "Head")
    region = make_unit("RG", "Region", parent=head)
    depot = make_unit("DP", "Depot", parent=region)
    warehouse = make_warehouse("WH-Q", org_unit=depot.pk)

    def queries() -> int:
        with CaptureQueriesContext(connection) as captured:
            assert selectors.team(org, warehouse)
        return len(captured)

    _unit_assignments(actor, org, two_orgs, keeper, [head, region, depot], 3, "few")
    few = queries()
    _unit_assignments(actor, org, two_orgs, keeper, [head, region, depot], 27, "more")
    many = queries()
    assert many == few, f"{few} queries for 3 assignments, {many} for 30"
    assert few <= 8


def test_unit_scopes_reach_the_warehouse_exactly_as_the_scope_engine_says(
    actor, org, two_orgs, roles, make_unit, make_warehouse
):
    """The team is worked out without building every assignment's scope; it must agree with the engine."""
    from core.rbac import selectors as rbac

    keeper, *_ = roles
    head = make_unit("HQ", "Head")
    region = make_unit("RG", "Region", parent=head)
    depot = make_unit("DP", "Depot", parent=region)
    sibling = make_unit("SB", "Sibling", parent=head)
    off = make_unit("OFF", "Closed", parent=head)
    under_off = make_unit("UO", "Under the closed one", parent=off)
    warehouse = make_warehouse("WH-Q", org_unit=depot.pk)
    other = make_warehouse("WH-N")  # no unit
    for number, unit_ in enumerate((head, region, depot, sibling, off, under_off)):
        user = member(two_orgs, org, f"u{number}")
        services.assign_role(
            actor, org, {"user": user.pk, "role": keeper.pk, "scope_mode": "ORG_UNIT", "org_unit": unit_.pk}
        )
    off.is_active = False  # closed after the assignments were made (a closed unit cannot be assigned)
    off.save(update_fields=["is_active"])
    inherit = services.create_role(
        None,
        org,
        {
            "code": "REGIONAL",
            "name_en": "Regional",
            "default_scope_type": "ORG_UNIT",
            "default_org_unit": region.pk,
            "permissions": [VIEW],
        },
    )
    user = member(two_orgs, org, "inheriting")
    services.assign_role(actor, org, {"user": user.pk, "role": inherit.pk, "scope_mode": "INHERIT"})
    # the other kinds of scope: a list that names the warehouse, a role whose default is a list, none, and everything
    listed = services.create_role(
        None,
        org,
        {
            "code": "LISTED",
            "name_en": "Listed",
            "default_scope_type": "WAREHOUSES",
            "default_warehouses": [warehouse.pk],
            "permissions": [VIEW],
        },
    )
    nothing = services.create_role(
        None, org, {"code": "NOTHING", "name_en": "Nothing", "default_scope_type": "NONE", "permissions": [VIEW]}
    )
    for name, role_, mode, extra in (
        ("named", keeper, "WAREHOUSES", {"warehouses": [warehouse.pk]}),
        ("named-other", keeper, "WAREHOUSES", {"warehouses": [other.pk]}),
        ("role-list", listed, "INHERIT", {}),
        ("none", nothing, "INHERIT", {}),
        ("everyone", roles[2], "INHERIT", {}),
    ):
        person = member(two_orgs, org, name)
        services.assign_role(actor, org, {"user": person.pk, "role": role_.pk, "scope_mode": mode, **extra})
    for target in (warehouse, other):
        expected = {
            a.pk
            for a in rbac.assignments(org).filter(is_active=True)
            if target.pk in rbac.assignment_scope(a).warehouse_ids
        }
        got = {a.pk for a in rbac.assignments_reaching_warehouse(org, target.pk, org_unit_id=target.org_unit_id)}
        assert got == expected, target.code
    reached = {a.user.username for a in rbac.assignments_reaching_warehouse(org, warehouse.pk, org_unit_id=depot.pk)}
    # HQ, region, depot, the inherited region, the person named for it and the role whose list names it. Not: the
    # sibling, the other list, "none", "everyone" (whole-organization holders are listed only when asked), nor the
    # closed unit and the one under it (a deactivated unit grants nothing below it).
    assert reached == {"u0", "u1", "u2", "inheriting", "named", "role-list"}


# ---------------------------------------------------------------- review of phase 4 (N7)
def test_listing_assignments_with_warehouse_lists_costs_the_same_queries_for_2_and_for_12(
    actor, org, two_orgs, roles, wh_a, wh_b
):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    keeper, *_ = roles

    def assign(count: int, prefix: str) -> None:
        for number in range(count):
            user = member(two_orgs, org, f"{prefix}{number}")
            services.assign_role(
                actor,
                org,
                {"user": user.pk, "role": keeper.pk, "scope_mode": "WAREHOUSES", "warehouses": [wh_a.pk, wh_b.pk]},
            )

    def queries() -> tuple[int, list]:
        with CaptureQueriesContext(connection) as captured:
            res = two_orgs.a.client.get("/api/v1/role-assignments/")
        assert res.status_code == 200
        return len(captured), res.json()["results"]

    assign(2, "few")
    queries()  # the first request fills the caches (permissions, scope); measure after it
    few, rows = queries()
    assert {w["code"] for w in rows[0]["warehouses"]} == {"WH-A", "WH-B"}  # still the codes, in order
    assign(10, "many")
    queries()  # assigning bumps the version of the cached scopes: warm them again, then measure
    many, rows = queries()
    assert len(rows) >= 12 and many == few, f"{few} queries for 2 assignments, {many} for 12"
