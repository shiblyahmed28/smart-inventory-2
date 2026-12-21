"""The reference scenario of docs/modules/rbac.md, the warehouse-visibility parts (4.2), against the seeded demo.

Warehouses A, B, C. Abul and Moinal: Store Keeper at A. Hossain and Kamrul: Store Keeper at B. Sumi: Supervisor at A
and B. Nazrul: Store In-Charge for the Head Office unit (A and C). The organization admin: the whole organization.
Sumi's stock enquiry is in test_stock_scope.py; her stock report and dashboard come with 8.x."""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.warehouses import services as wh
from apps.warehouses.models import Warehouse
from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin
from core.accounts.models import User
from core.common.exceptions import PermissionDeniedError
from core.organizations.models import Organization, OrgUnit
from core.organizations.tests.fixtures import client_for
from core.rbac import selectors, services
from core.rbac.models import Role, RoleAssignment

pytestmark = pytest.mark.django_db

VIEW = "warehouses.warehouse.view"


@pytest.fixture(autouse=True)
def seeded(monkeypatch):
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Test-only-9x!")
    MockKeycloakAdmin.clear()
    call_command("seed_demo", stdout=StringIO())


@pytest.fixture
def org():
    return Organization.objects.get(code="SPECTRUM-DEMO")


@pytest.fixture
def ids(org):
    return {w.code: w.pk for w in Warehouse.objects.filter(organization=org)}


def client(username, org):
    return client_for(User.objects.get(username=username), org)


def listed(username, org):
    rows = client(username, org).get(reverse("warehouse-list")).json()["results"]
    return sorted(r["code"] for r in rows)


def test_the_demo_has_three_warehouses_with_location_trees(org, ids):
    assert set(ids) == {"WH-A", "WH-B", "WH-C"}
    shelf = wh.selectors.locations(org).filter(warehouse_id=ids["WH-A"], full_code="A-01-R2-S3")
    assert shelf.exists()  # Zone > Aisle > Rack > Shelf


def test_abul_lists_only_wh_a_and_wh_b_is_not_found(org, ids):
    assert listed("abul", org) == ["WH-A"]
    abul = client("abul", org)
    assert abul.get(reverse("warehouse-detail", kwargs={"pk": ids["WH-A"]})).status_code == 200
    for other in ("WH-B", "WH-C"):
        assert abul.get(reverse("warehouse-detail", kwargs={"pk": ids[other]})).status_code == 404
        assert abul.get(reverse("warehouse-locations", kwargs={"pk": ids[other]})).status_code == 404
    codes = {r["warehouse_code"] for r in abul.get(reverse("location-list"), {"page_size": 200}).json()["results"]}
    assert codes == {"WH-A"}


def test_moinal_sees_what_abul_sees_and_hossain_and_kamrul_see_wh_b(org):
    assert listed("moinal", org) == ["WH-A"]
    assert listed("hossain", org) == listed("kamrul", org) == ["WH-B"]


def test_sumi_sees_wh_a_and_wh_b_and_never_wh_c(org, ids):
    assert listed("sumi", org) == ["WH-A", "WH-B"]
    assert client("sumi", org).get(reverse("warehouse-detail", kwargs={"pk": ids["WH-C"]})).status_code == 404


def test_nazrul_reaches_the_warehouses_of_head_office_and_not_the_chattogram_depot(org, ids):
    assert listed("nazrul", org) == ["WH-A", "WH-C"]
    assert client("nazrul", org).get(reverse("warehouse-detail", kwargs={"pk": ids["WH-B"]})).status_code == 404


def test_the_organization_admin_and_management_see_every_warehouse(org):
    assert listed("orgadmin", org) == listed("mgmt", org) == ["WH-A", "WH-B", "WH-C"]


def test_the_gate_guard_holds_no_warehouse_permission(org):
    assert client("guard", org).get(reverse("warehouse-list")).status_code == 403


def test_a_warehouse_added_later_to_head_office_reaches_nazrul_at_once(org, ids):
    ho = OrgUnit.objects.get(organization=org, code="HO")
    admin = User.objects.get(username="orgadmin")
    new = wh.create_warehouse(admin, org, {"code": "WH-D", "name_en": "New store", "org_unit": ho.pk})
    assert listed("nazrul", org) == ["WH-A", "WH-C", "WH-D"]
    assert listed("abul", org) == ["WH-A"]  # a named list does not grow by itself
    wh.update_warehouse(admin, new, {"org_unit": OrgUnit.objects.get(organization=org, code="CTG").pk})
    assert listed("nazrul", org) == ["WH-A", "WH-C"]


def test_abul_cannot_give_himself_the_supervisor_role(org):
    abul = User.objects.get(username="abul")
    supervisor = Role.objects.get(organization=org, code="SUPERVISOR")
    with pytest.raises(PermissionDeniedError) as refused:
        services.assign_role(abul, org, {"user": abul.pk, "role": supervisor.pk, "scope_mode": "INHERIT"})
    assert refused.value.code == "self_assignment"


def test_sumi_cannot_grant_a_scope_she_does_not_hold(org, ids):
    sumi, guard = User.objects.get(username="sumi"), User.objects.get(username="guard")
    supervisor = Role.objects.get(organization=org, code="SUPERVISOR")
    services.assign_role(  # inside her own warehouses: fine
        sumi, org, {"user": guard.pk, "role": supervisor.pk, "scope_mode": "WAREHOUSES", "warehouses": [ids["WH-A"]]}
    )
    with pytest.raises(PermissionDeniedError) as refused:
        services.assign_role(
            sumi, org, {"user": User.objects.get(username="hossain").pk, "role": supervisor.pk,
                        "scope_mode": "WAREHOUSES", "warehouses": [ids["WH-C"]]},
        )  # fmt: skip
    assert refused.value.code == "cannot_grant"


def test_removing_moinals_assignment_takes_effect_on_his_next_request(org):
    moinal = User.objects.get(username="moinal")
    admin = User.objects.get(username="orgadmin")
    assert listed("moinal", org) == ["WH-A"]
    services.revoke_assignment(admin, RoleAssignment.objects.get(user=moinal, is_active=True))
    assert client("moinal", org).get(reverse("warehouse-list")).status_code == 403


def test_the_effective_access_of_a_user_lists_the_warehouses(org, ids):
    body = client("sumi", org).get("/api/v1/me/").json()
    held = {p["code"]: p for p in body["permissions"]}
    assert set(held[VIEW]["warehouse_ids"]) == {str(ids["WH-A"]), str(ids["WH-B"])}
    assert selectors.effective_scope(User.objects.get(username="abul"), org, VIEW).warehouse_ids == {ids["WH-A"]}


def test_the_warehouse_team_names_the_people_of_each_warehouse(org, ids):
    team = client("orgadmin", org).get(reverse("warehouse-team", kwargs={"pk": ids["WH-B"]})).json()
    by_role = {g["role"]["code"]: sorted(m["username"] for m in g["members"]) for g in team}
    assert by_role == {"STORE_KEEPER": ["hossain", "kamrul"], "SUPERVISOR": ["sumi"]}
    team_a = client("orgadmin", org).get(reverse("warehouse-team", kwargs={"pk": ids["WH-A"]})).json()
    by_role_a = {g["role"]["code"]: sorted(m["username"] for m in g["members"]) for g in team_a}
    assert by_role_a == {
        "GATE_GUARD": ["guard"], "STORE_INCHARGE": ["nazrul"], "STORE_KEEPER": ["abul", "moinal"],
        "SUPERVISOR": ["sumi"],
    }  # fmt: skip


def test_notifications_for_a_warehouse_go_to_its_team_only(org, ids):
    users = selectors.user_ids_with_role_in_scope(org.pk, {"STORE_KEEPER"}, warehouse_id=ids["WH-B"])
    assert users == set(User.objects.filter(username__in=["hossain", "kamrul"]).values_list("pk", flat=True))
