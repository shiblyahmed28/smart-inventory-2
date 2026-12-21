"""`/audit-logs/`, `/login-events/`, `/me/login-events/`: permission, scope, organization, input."""

import uuid

import pytest
from django.utils import timezone

from core.accounts.models import UserProfile
from core.audit import services as audit
from core.audit.models import LoginEvent
from core.organizations import services as org_services
from core.organizations.tests.factories import make_member
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db


@pytest.fixture
def units(two_orgs):
    org = two_orgs.a.organization
    return (
        org_services.create_org_unit(None, org, {"code": "IN", "name_en": "Inside"}),
        org_services.create_org_unit(None, org, {"code": "OUT", "name_en": "Outside"}),
    )


def scoped_client(organization, user_factory, codes, unit):
    """A member holding `codes` in the subtree of `unit`."""
    user = user_factory()
    grant(user, organization, codes, "ORG_UNIT", default_org_unit=unit.pk)
    return client_for(user, organization)


def login_event(user, event_type="LOGIN") -> LoginEvent:
    return LoginEvent.objects.create(
        user=user, event_type=event_type, keycloak_event_id=uuid.uuid4().hex, at=timezone.now()
    )


# ---------------------------------------------------------------- audit log
def test_list_and_detail(two_orgs, units):
    body = two_orgs.a.client.get("/api/v1/audit-logs/?action=organizations.org_unit.created").json()
    assert {row["object_id"] for row in body["results"]} == {str(u.pk) for u in units}
    assert two_orgs.a.client.get(f"/api/v1/audit-logs/{body['results'][0]['id']}/").status_code == 200


def test_newest_first_and_cursor_paginated(two_orgs, units):
    body = two_orgs.a.client.get("/api/v1/audit-logs/?action=organizations.org_unit.created&page_size=1").json()
    assert body["count"] is None and body["next"]
    assert body["results"][0]["object_id"] == str(units[1].pk)


def test_filter_by_object(two_orgs, units):
    body = two_orgs.a.client.get(f"/api/v1/audit-logs/?object_id={units[0].pk}").json()
    assert [row["object_id"] for row in body["results"]] == [str(units[0].pk)]


def test_no_permission_is_403(two_orgs):
    client = two_orgs.nobody(two_orgs.a.organization)
    assert client.get("/api/v1/audit-logs/").status_code == 403
    assert client.get(f"/api/v1/audit-logs/{uuid.uuid4()}/").status_code == 403


def test_another_organizations_entry_is_404(two_orgs):
    entry = audit.record(
        two_orgs.b.user, "test.secret_of_b", two_orgs.b.organization, organization=two_orgs.b.organization
    )
    assert two_orgs.b.client.get(f"/api/v1/audit-logs/{entry.pk}/").status_code == 200
    assert two_orgs.a.client.get(f"/api/v1/audit-logs/{entry.pk}/").status_code == 404
    assert two_orgs.a.client.get("/api/v1/audit-logs/?action=test.secret_of_b").json()["results"] == []


def test_entries_without_an_organization_are_not_served(two_orgs):
    entry = audit.record(two_orgs.a.user, "test.global", two_orgs.a.user)
    assert two_orgs.a.client.get(f"/api/v1/audit-logs/{entry.pk}/").status_code == 404


def test_a_super_admin_reads_the_entries_that_belong_to_no_organization(two_orgs):
    entry = audit.record(two_orgs.a.user, "test.system_level", two_orgs.a.user)
    assert entry.organization_id is None
    root = two_orgs.super_client(two_orgs.a.organization)
    rows = root.get("/api/v1/audit-logs/?scope=system").json()["results"]
    assert str(entry.pk) in {row["id"] for row in rows}
    assert {row["organization"] for row in rows} == {None}
    assert "test.system_level" not in {r["action"] for r in root.get("/api/v1/audit-logs/").json()["results"]}


def test_an_organization_admin_cannot_ask_for_the_system_entries(two_orgs):
    audit.record(two_orgs.a.user, "test.system_level", two_orgs.a.user)
    audit.record(two_orgs.b.user, "test.of_b", two_orgs.b.user, organization=two_orgs.b.organization)
    rows = two_orgs.a.client.get("/api/v1/audit-logs/?scope=system").json()["results"]
    assert "test.system_level" not in {row["action"] for row in rows}  # silently the organization's own entries
    assert "test.of_b" not in {row["action"] for row in rows}


def test_a_unit_scoped_reader_sees_only_their_units(two_orgs, units, user_factory):
    inside, outside = units
    client = scoped_client(two_orgs.a.organization, user_factory, ["audit.log.view"], inside)
    rows = client.get("/api/v1/audit-logs/").json()["results"]
    assert {row["org_unit_id"] for row in rows} == {str(inside.pk)}
    hidden = audit.record(None, "test.outside", outside, org_unit_id=outside.pk)
    org_wide = audit.record(None, "test.org_wide", two_orgs.a.organization, organization=two_orgs.a.organization)
    assert client.get(f"/api/v1/audit-logs/{hidden.pk}/").status_code == 404
    assert client.get(f"/api/v1/audit-logs/{org_wide.pk}/").status_code == 404


@pytest.mark.parametrize("query", ["object_id=not-a-uuid", "actor=not-a-uuid"])
def test_invalid_filter_is_400(two_orgs, query):
    assert two_orgs.a.client.get(f"/api/v1/audit-logs/?{query}").status_code == 400


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_there_is_no_way_to_write_through_the_api(two_orgs, method):
    entry = audit.record(None, "test.kept", two_orgs.a.organization, organization=two_orgs.a.organization)
    response = getattr(two_orgs.a.client, method)(f"/api/v1/audit-logs/{entry.pk}/", {}, format="json")
    assert response.status_code in (403, 405)


# ---------------------------------------------------------------- login history of others
def test_login_events_of_members(two_orgs):
    mine, theirs = login_event(two_orgs.a.user), login_event(two_orgs.b.user)
    ids = {row["id"] for row in two_orgs.a.client.get("/api/v1/login-events/").json()["results"]}
    assert str(mine.pk) in ids and str(theirs.pk) not in ids


def test_login_events_no_permission_is_403(two_orgs):
    assert two_orgs.nobody(two_orgs.a.organization).get("/api/v1/login-events/").status_code == 403


def test_asking_for_another_organizations_user_finds_nothing(two_orgs):
    login_event(two_orgs.b.user)
    assert two_orgs.a.client.get(f"/api/v1/login-events/?user={two_orgs.b.user.pk}").json()["results"] == []


def test_naming_another_organization_is_403(two_orgs):
    client = client_for(two_orgs.a.user, two_orgs.b.organization)
    assert client.get("/api/v1/login-events/").status_code == 403
    assert client.get("/api/v1/audit-logs/").status_code == 403


def test_login_events_follow_the_unit_scope(two_orgs, units, user_factory):
    inside, outside = units
    near, far = user_factory(), user_factory()
    for user, unit in ((near, inside), (far, outside)):
        make_member(user, two_orgs.a.organization)
        UserProfile.objects.create(user=user, org_unit=unit)
        login_event(user)
    client = scoped_client(two_orgs.a.organization, user_factory, ["audit.login.view"], inside)
    assert {row["user"] for row in client.get("/api/v1/login-events/").json()["results"]} == {str(near.pk)}


def test_a_shared_persons_sign_ins_are_hidden_from_an_organization_admin(two_orgs, user_factory):
    shared = user_factory()
    make_member(shared, two_orgs.a.organization)
    make_member(shared, two_orgs.b.organization, default=False)
    login_event(shared)
    url = f"/api/v1/login-events/?user={shared.pk}"
    assert two_orgs.a.client.get(url).json()["results"] == []
    assert len(two_orgs.super_client(two_orgs.a.organization).get(url).json()["results"]) == 1


def test_a_super_admins_sign_ins_are_hidden_from_an_organization_admin(two_orgs, user_factory):
    boss = user_factory(is_super_admin=True)
    make_member(boss, two_orgs.a.organization)
    login_event(boss)
    assert two_orgs.a.client.get(f"/api/v1/login-events/?user={boss.pk}").json()["results"] == []


def test_login_events_invalid_filter_is_400(two_orgs):
    assert two_orgs.a.client.get("/api/v1/login-events/?user=not-a-uuid").status_code == 400


# ---------------------------------------------------------------- my own history
def test_my_login_events_are_only_mine(two_orgs):
    mine = login_event(two_orgs.a.user)
    login_event(two_orgs.b.user)
    login_event(None, "LOGIN_ERROR")
    rows = two_orgs.a.client.get("/api/v1/me/login-events/").json()["results"]
    assert [row["id"] for row in rows] == [str(mine.pk)]


def test_my_login_events_need_no_permission(two_orgs):
    assert two_orgs.nobody(two_orgs.a.organization).get("/api/v1/me/login-events/").status_code == 200


def test_the_request_is_recorded_on_the_entry(two_orgs):
    two_orgs.a.client.post(
        "/api/v1/employees/",
        {"employee_no": "E77", "name_en": "Rahim"},
        format="json",
        HTTP_USER_AGENT="Probe/2.0",
        HTTP_X_FORWARDED_FOR="203.0.113.44",
        HTTP_X_REQUEST_ID="req-audit-0001",
    )
    row = two_orgs.a.client.get("/api/v1/audit-logs/?action=accounts.employee.created").json()["results"][0]
    assert (row["ip"], row["user_agent"], row["request_id"], row["actor"]) == (
        "203.0.113.44", "Probe/2.0", "req-audit-0001", str(two_orgs.a.user.pk),
    )  # fmt: skip
