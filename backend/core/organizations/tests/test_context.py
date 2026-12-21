"""`X-Organization-Id` resolution (docs/API.md §3 step 2)."""

import pytest
from django.urls import reverse

from core.organizations.tests.factories import make_member, make_org
from core.organizations.tests.fixtures import client_for

pytestmark = pytest.mark.django_db
URL = "org-unit-list"  # any organization-scoped endpoint


def get(client):
    return client.get(reverse(URL))


def test_member_with_header_is_allowed(two_orgs):
    assert get(two_orgs.a.client).status_code == 200


def test_non_member_header_is_403_with_a_stable_code(two_orgs):
    res = get(client_for(two_orgs.a.user, two_orgs.b.organization))
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "organization_forbidden"
    assert res.json()["error"]["message_bn"]


def test_missing_header_uses_the_default_membership(two_orgs):
    assert get(client_for(two_orgs.a.user)).status_code == 200


def test_missing_header_without_any_membership_is_403(user_factory):
    assert get(client_for(user_factory())).status_code == 403


def test_unknown_organization_id_is_403_not_404(two_orgs):
    assert get(client_for(two_orgs.a.user, "00000000-0000-0000-0000-000000000000")).status_code == 403


def test_malformed_header_is_400(two_orgs):
    res = get(client_for(two_orgs.a.user, "nope"))
    assert res.status_code == 400 and res.json()["error"]["details"][0]["field"] == "X-Organization-Id"


def test_inactive_membership_is_403(two_orgs, user_factory):
    user = user_factory()
    make_member(user, two_orgs.a.organization, active=False)
    assert get(client_for(user, two_orgs.a.organization)).status_code == 403


def test_inactive_organization_is_403_even_for_a_member(two_orgs):
    two_orgs.a.organization.deactivate()
    assert get(two_orgs.a.client).status_code == 403


def test_super_admin_may_name_any_active_organization(two_orgs):
    assert get(two_orgs.super_client(two_orgs.b.organization)).status_code == 200
    two_orgs.b.organization.deactivate()
    assert get(two_orgs.super_client(two_orgs.b.organization)).status_code == 403


def test_super_admin_without_header_and_membership_is_403(two_orgs):
    res = get(two_orgs.super_client())
    assert res.status_code == 403


def test_the_header_decides_which_organizations_data_is_returned(two_orgs, user_factory):
    user = user_factory()
    make_member(user, two_orgs.a.organization)
    make_member(user, two_orgs.b.organization, default=False)
    from core.organizations.models import OrgUnit

    OrgUnit.objects.create(organization=two_orgs.a.organization, code="A1", name_en="a")
    OrgUnit.objects.create(organization=two_orgs.b.organization, code="B1", name_en="b")
    assert [r["code"] for r in get(client_for(user, two_orgs.a.organization)).json()["results"]] == ["A1"]
    assert [r["code"] for r in get(client_for(user, two_orgs.b.organization)).json()["results"]] == ["B1"]
    assert [r["code"] for r in get(client_for(user)).json()["results"]] == ["A1"]  # default membership
    assert make_org("ORG-A") == two_orgs.a.organization
