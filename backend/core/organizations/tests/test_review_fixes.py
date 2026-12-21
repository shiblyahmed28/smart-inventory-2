"""Phase 1 review S1, S2, S3, S6, S8, S9."""

import pytest
from django.urls import reverse

from core.accounts.models import UserProfile
from core.common import events
from core.common.exceptions import ValidationFailed
from core.organizations import services
from core.organizations.models import OrganizationMembership
from core.organizations.tests.factories import make_member
from core.organizations.tests.fixtures import grant
from core.rbac import selectors as rbac_selectors
from core.rbac.tests.helpers import unit

pytestmark = pytest.mark.django_db


def scoped_client(two_orgs, org, codes, unit_obj):
    from core.organizations.tests.fixtures import client_for

    user = two_orgs.new_user()
    grant(user, org, codes, "ORG_UNIT", default_org_unit=unit_obj.pk)
    return client_for(user, org), user


def test_s1_a_unit_scoped_manager_only_touches_cost_centres_of_their_unit(two_orgs):
    org = two_orgs.a.organization
    mine, other = unit(org, "MINE"), unit(org, "OTHER")
    client, _ = scoped_client(two_orgs, org, ["orgs.unit.manage"], mine)
    ok = client.post(
        reverse("cost-centre-list"), {"code": "C1", "name_en": "x", "org_unit": str(mine.pk)}, format="json"
    )
    assert ok.status_code == 201
    for body in ({"code": "C2", "name_en": "x", "org_unit": str(other.pk)}, {"code": "C3", "name_en": "x"}):
        assert client.post(reverse("cost-centre-list"), body, format="json").status_code == 400
    foreign = services.create_cost_centre(two_orgs.a.user, org, {"code": "C4", "name_en": "x", "org_unit": other.pk})
    res = client.patch(reverse("cost-centre-detail", kwargs={"pk": foreign.pk}), {"name_en": "y"}, format="json")
    assert res.status_code == 404


def test_s2_a_unit_head_must_belong_to_the_organization(two_orgs):
    a, b = two_orgs.a.organization, two_orgs.b.organization
    with pytest.raises(ValidationFailed):
        services.create_org_unit(None, a, {"code": "U", "name_en": "U", "head_user": two_orgs.b.user.pk})
    assert b  # the head of B is a stranger to A
    services.create_org_unit(None, a, {"code": "U2", "name_en": "U2", "head_user": two_orgs.a.user.pk})


def test_s3_only_a_super_admin_deactivates_or_reactivates_an_organization(two_orgs):
    org = two_orgs.a.organization  # tenant A's user holds every permission, including orgs.organization.manage
    url = reverse("organization-detail", kwargs={"pk": org.pk})
    assert two_orgs.a.client.delete(url).status_code == 403
    assert two_orgs.a.client.post(reverse("organization-reactivate", kwargs={"pk": org.pk})).status_code == 403
    assert two_orgs.a.client.patch(url, {"name_en": "Renamed"}, format="json").status_code == 200
    assert two_orgs.super_client(org).delete(url).status_code == 200


def test_s6_memberships_and_assignments_are_limited_to_the_users_in_reach(two_orgs):
    org = two_orgs.a.organization
    mine, other = unit(org, "MINE"), unit(org, "OTHER")
    client, _ = scoped_client(two_orgs, org, ["users.user.view"], mine)
    insider, outsider = two_orgs.new_user(username="insider"), two_orgs.new_user(username="outsider")
    for user, u in ((insider, mine), (outsider, other)):
        make_member(user, org)
        UserProfile.objects.update_or_create(user=user, defaults={"org_unit": u})
    seen = {m["username"] for m in client.get(reverse("membership-list")).json()["results"]}
    assert "insider" in seen and "outsider" not in seen


def test_s8_organization_writes_publish_events(two_orgs, django_capture_on_commit_callbacks):
    org = two_orgs.a.organization
    seen: list[str] = []
    names = ["organizations.organization.updated", "organizations.cost_centre.created",
             "organizations.fiscal_year.created", "organizations.membership.created"]  # fmt: skip
    for name in names:
        events.subscribe(name, lambda _n=name, **kw: seen.append(_n))
    try:
        with django_capture_on_commit_callbacks(execute=True):
            services.update_organization(two_orgs.super_admin, org, {"name_en": "New name"})
            services.create_cost_centre(two_orgs.super_admin, org, {"code": "E1", "name_en": "x"})
            services.create_fiscal_year(
                two_orgs.super_admin, org, {"code": "2040-41", "start_date": "2040-07-01", "end_date": "2041-06-30"}
            )
            services.add_membership(two_orgs.super_admin, org, two_orgs.new_user(username="z").pk, None)
    finally:
        events.clear_subscribers()
        events.subscribe(
            "organizations.org_unit.changed", __import__("core.rbac.handlers", fromlist=["x"]).on_org_unit_changed
        )
    assert sorted(set(seen)) == sorted(names)


def test_s9_a_deactivated_membership_grants_nothing_even_outside_a_request(two_orgs):
    org = two_orgs.a.organization
    user = two_orgs.a.user
    assert rbac_selectors.effective_scope(user, org, "users.user.view").granted
    membership = OrganizationMembership.objects.get(user=user, organization=org)
    services.deactivate_membership(two_orgs.super_admin, membership)
    assert not rbac_selectors.effective_scope(user, org, "users.user.view").granted
    services.reactivate_membership(two_orgs.super_admin, membership)
    assert rbac_selectors.effective_scope(user, org, "users.user.view").granted


def test_more_organization_events_unit_update_and_default_membership(two_orgs, django_capture_on_commit_callbacks):
    org = two_orgs.a.organization
    seen: list[str] = []
    names = ["organizations.org_unit.updated", "organizations.membership.default_changed"]
    for name in names:
        events.subscribe(name, lambda _n=name, **kw: seen.append(_n))
    try:
        with django_capture_on_commit_callbacks(execute=True):
            u = services.create_org_unit(None, org, {"code": "EV", "name_en": "Ev"})
            services.update_org_unit(two_orgs.super_admin, u, {"name_en": "Ev2"})
            m = OrganizationMembership.objects.get(user=two_orgs.a.user, organization=org)
            services.set_default_membership(two_orgs.super_admin, m)
    finally:
        events.clear_subscribers()
        events.subscribe(
            "organizations.org_unit.changed", __import__("core.rbac.handlers", fromlist=["x"]).on_org_unit_changed
        )
    assert sorted(set(seen)) == sorted(names)
