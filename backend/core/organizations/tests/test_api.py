"""Endpoint tests: allowed (2xx), no permission (403), invalid input (400); other organization: tests/isolation."""

import pytest
from django.urls import reverse

from core.organizations.models import CostCentre, OrganizationMembership, OrgUnit
from core.organizations.tests.factories import make_member

pytestmark = pytest.mark.django_db


def post(client, name, body, **kw):
    return client.post(reverse(name, kwargs=kw) if kw else reverse(name), body, format="json")


def error(res):
    return res.json()["error"]


# ------------------------------------------------------------------------------------------ organizations
def test_super_admin_creates_updates_deactivates_and_reactivates_an_organization(two_orgs):
    admin = two_orgs.super_client()
    res = post(admin, "organization-list", {"code": "new-co", "name_en": "New Co", "brand_color": "#1f4e79"})
    assert res.status_code == 201
    body = res.json()
    assert (body["code"], body["brand_color"], body["fiscal_year_start_month"], body["valuation_method"]) == (
        "NEW-CO", "#1F4E79", 7, "WEIGHTED_AVERAGE",
    )  # fmt: skip
    url = reverse("organization-detail", kwargs={"pk": body["id"]})
    assert admin.get(url).status_code == 200
    patched = admin.patch(url, {"name_bn": "নতুন", "code": "IGNORED"}, format="json")
    assert patched.status_code == 200 and patched.json()["name_bn"] == "নতুন" and patched.json()["code"] == "NEW-CO"
    deleted = admin.delete(url)
    assert deleted.status_code == 200 and deleted.json()["is_active"] is False
    back = admin.post(reverse("organization-reactivate", kwargs={"pk": body["id"]}))
    assert back.status_code == 200 and back.json()["is_active"] is True


def test_a_member_may_read_but_not_write_organizations(two_orgs):
    member = two_orgs.nobody(two_orgs.a.organization)
    pk = two_orgs.a.organization.pk
    assert member.get(reverse("organization-detail", kwargs={"pk": pk})).status_code == 200
    for res in (
        post(member, "organization-list", {"code": "X1", "name_en": "x"}),
        member.patch(reverse("organization-detail", kwargs={"pk": pk}), {"name_en": "y"}, format="json"),
        member.delete(reverse("organization-detail", kwargs={"pk": pk})),
        post(member, "organization-reactivate", {}, pk=pk),
    ):
        assert res.status_code == 403 and error(res)["code"] == "permission_denied"


def test_invalid_organization_input_is_400_with_the_field(two_orgs):
    admin = two_orgs.super_client()
    for body, field in [
        ({"name_en": "no code"}, "code"),
        ({"code": "bad code!", "name_en": "x"}, "code"),
        ({"code": "LOWC", "name_en": "x", "brand_color": "#FFEB3B"}, "brand_color"),
        ({"code": "BADC", "name_en": "x", "brand_color": "red"}, "brand_color"),
        ({"code": "MON", "name_en": "x", "fiscal_year_start_month": 13}, "fiscal_year_start_month"),
        ({"code": "VAL", "name_en": "x", "valuation_method": "LIFO"}, "valuation_method"),
        ({"code": "TZ", "name_en": "x", "timezone": "Mars/Base"}, "timezone"),
        ({"code": "ORG-A", "name_en": "dup"}, "code"),
    ]:
        res = post(admin, "organization-list", body)
        assert res.status_code == 400, body
        assert error(res)["code"] == "validation_error" and error(res)["details"][0]["field"] == field, body


def test_low_contrast_brand_colour_on_update_is_400(two_orgs):
    url = reverse("organization-detail", kwargs={"pk": two_orgs.a.organization.pk})
    res = two_orgs.super_client().patch(url, {"brand_color": "#EEEEEE"}, format="json")
    assert res.status_code == 400 and error(res)["details"][0]["code"] == "low_contrast"


def test_super_admin_sees_every_organization_a_member_only_their_own(two_orgs):
    assert {r["code"] for r in two_orgs.super_client().get(reverse("organization-list")).json()["results"]} == {
        "ORG-A", "ORG-B",
    }  # fmt: skip
    assert [r["code"] for r in two_orgs.b.client.get(reverse("organization-list")).json()["results"]] == ["ORG-B"]


def test_organization_filters_and_search(two_orgs):
    admin = two_orgs.super_client()
    assert admin.get(reverse("organization-list") + "?search=org-b").json()["count"] == 1
    two_orgs.b.organization.deactivate()
    assert admin.get(reverse("organization-list") + "?is_active=false").json()["count"] == 1
    assert admin.get(reverse("organization-list") + "?is_active=maybe").status_code == 400


# ------------------------------------------------------------------------------------------ org units
def test_org_unit_lifecycle_and_tree(two_orgs):
    admin = two_orgs.super_client(two_orgs.a.organization)
    root = post(admin, "org-unit-list", {"code": "ho", "name_en": "Head Office", "type": "HQ"})
    assert root.status_code == 201 and root.json()["code"] == "HO" and root.json()["parent"] is None
    child = post(
        admin,
        "org-unit-list",
        {"code": "acc", "name_en": "Accounts", "type": "DEPARTMENT", "parent": root.json()["id"]},
    )
    assert child.status_code == 201 and child.json()["parent"] == root.json()["id"]
    tree = admin.get(reverse("org-unit-tree")).json()
    assert [n["code"] for n in tree] == ["HO"] and [c["code"] for c in tree[0]["children"]] == ["ACC"]
    url = reverse("org-unit-detail", kwargs={"pk": child.json()["id"]})
    assert admin.patch(url, {"name_bn": "হিসাব"}, format="json").json()["name_bn"] == "হিসাব"
    assert admin.delete(url).json()["is_active"] is False
    assert admin.get(reverse("org-unit-tree")).json()[0]["children"] == []  # inactive hidden
    assert admin.get(reverse("org-unit-tree") + "?include_inactive=1").json()[0]["children"][0]["is_active"] is False
    assert post(admin, "org-unit-reactivate", {}, pk=child.json()["id"]).json()["is_active"] is True


def test_moving_a_unit_under_its_own_descendant_is_400(two_orgs):
    admin = two_orgs.super_client(two_orgs.a.organization)
    org = two_orgs.a.organization
    top = OrgUnit.objects.create(organization=org, code="T", name_en="t")
    mid = OrgUnit.objects.create(organization=org, code="M", name_en="m", parent=top)
    low = OrgUnit.objects.create(organization=org, code="L", name_en="l", parent=mid)
    res = post(admin, "org-unit-move", {"parent": str(low.pk)}, pk=top.pk)
    assert res.status_code == 400 and error(res)["details"][0]["code"] == "cycle"
    assert post(admin, "org-unit-move", {"parent": str(top.pk)}, pk=top.pk).status_code == 400
    ok = post(admin, "org-unit-move", {"parent": None}, pk=low.pk)
    assert ok.status_code == 200 and ok.json()["parent"] is None
    assert post(admin, "org-unit-move", {}, pk=low.pk).status_code == 400  # `parent` is required (null = root)


def test_org_unit_input_errors_and_permissions(two_orgs):
    admin = two_orgs.super_client(two_orgs.a.organization)
    OrgUnit.objects.create(organization=two_orgs.a.organization, code="HO", name_en="x")
    for body in (
        {"name_en": "no code"},
        {"code": "X", "name_en": "bad type", "type": "PLANET"},
        {"code": "HO", "name_en": "duplicate"},
        {"code": "Y", "name_en": "orphan", "parent": "00000000-0000-0000-0000-000000000000"},
    ):
        assert post(admin, "org-unit-list", body).status_code == 400, body
    member = two_orgs.nobody(two_orgs.a.organization)
    assert post(member, "org-unit-list", {"code": "Z", "name_en": "z"}).status_code == 403
    assert member.get(reverse("org-unit-list")).status_code == 200


def test_org_unit_filters(two_orgs):
    org = two_orgs.a.organization
    OrgUnit.objects.create(organization=org, code="HO", name_en="Head", type="HQ")
    OrgUnit.objects.create(organization=org, code="Z1", name_en="Zone", type="ZONE")
    url = reverse("org-unit-list")
    assert two_orgs.a.client.get(url + "?type=ZONE").json()["count"] == 1
    assert two_orgs.a.client.get(url + "?search=head").json()["count"] == 1
    assert two_orgs.a.client.get(url + "?ordering=-code").json()["results"][0]["code"] == "Z1"


# ------------------------------------------------------------------------------------------ cost centres
def test_cost_centre_lifecycle(two_orgs):
    admin = two_orgs.super_client(two_orgs.a.organization)
    unit = OrgUnit.objects.create(organization=two_orgs.a.organization, code="ICT", name_en="ICT")
    res = post(admin, "cost-centre-list", {"code": "cc-1", "name_en": "ICT running costs", "org_unit": str(unit.pk)})
    assert res.status_code == 201 and res.json()["org_unit"] == str(unit.pk)
    url = reverse("cost-centre-detail", kwargs={"pk": res.json()["id"]})
    assert admin.patch(url, {"name_en": "Renamed"}, format="json").json()["name_en"] == "Renamed"
    assert admin.delete(url).json()["is_active"] is False
    assert post(admin, "cost-centre-reactivate", {}, pk=res.json()["id"]).json()["is_active"] is True
    assert CostCentre.objects.get(code="CC-1").organization == two_orgs.a.organization
    assert post(admin, "cost-centre-list", {"code": "CC-1", "name_en": "dup"}).status_code == 400
    assert post(admin, "cost-centre-list", {"name_en": "no code"}).status_code == 400
    assert (
        post(two_orgs.nobody(two_orgs.a.organization), "cost-centre-list", {"code": "Q", "name_en": "q"}).status_code
        == 403
    )


# ------------------------------------------------------------------------------------------ fiscal years
def test_fiscal_year_create_list_and_validation(two_orgs):
    admin = two_orgs.super_client(two_orgs.a.organization)
    body = {"code": "2026-27", "start_date": "2026-07-01", "end_date": "2027-06-30"}
    res = post(admin, "fiscal-year-list", body)
    assert res.status_code == 201 and res.json()["is_closed"] is False
    assert two_orgs.nobody(two_orgs.a.organization).get(reverse("fiscal-year-list")).json()["count"] == 1
    assert two_orgs.a.client.get(reverse("fiscal-year-detail", kwargs={"pk": res.json()["id"]})).status_code == 200
    overlap = post(admin, "fiscal-year-list", {"code": "O", "start_date": "2027-01-01", "end_date": "2027-12-31"})
    assert overlap.status_code == 409
    inverted = post(admin, "fiscal-year-list", {"code": "I", "start_date": "2030-01-02", "end_date": "2030-01-01"})
    assert inverted.status_code == 400
    assert post(admin, "fiscal-year-list", {"code": "M"}).status_code == 400
    assert post(two_orgs.nobody(two_orgs.a.organization), "fiscal-year-list", body).status_code == 403
    assert (
        admin.delete(reverse("fiscal-year-detail", kwargs={"pk": res.json()["id"]})).status_code == 405
    )  # never deleted


# ------------------------------------------------------------------------------------------ memberships
def test_membership_lifecycle(two_orgs, user_factory):
    admin = two_orgs.super_client(two_orgs.a.organization)
    newcomer = user_factory(username="newcomer")
    res = post(admin, "membership-list", {"user": str(newcomer.pk)})
    assert res.status_code == 201 and res.json()["is_default"] is True and res.json()["username"] == "newcomer"
    assert post(admin, "membership-list", {"user": str(newcomer.pk)}).status_code == 409
    other = make_member(newcomer, two_orgs.b.organization, default=False)
    url = reverse("membership-detail", kwargs={"pk": other.pk})
    # memberships of another organization are not reachable through organization A
    assert admin.get(url).status_code == 404
    mine = reverse("membership-detail", kwargs={"pk": res.json()["id"]})
    assert admin.delete(mine).json()["is_active"] is False
    assert post(admin, "membership-reactivate", {}, pk=res.json()["id"]).json()["is_active"] is True
    assert OrganizationMembership.objects.filter(user=newcomer, is_default=True).count() == 1


def test_making_a_membership_the_default_clears_the_other(two_orgs, user_factory):
    user = user_factory()
    first = make_member(user, two_orgs.a.organization)
    second = make_member(user, two_orgs.b.organization, default=False)
    admin = two_orgs.super_client(two_orgs.b.organization)
    res = admin.patch(reverse("membership-detail", kwargs={"pk": second.pk}), {"is_default": True}, format="json")
    assert res.status_code == 200 and res.json()["is_default"] is True
    first.refresh_from_db()
    assert first.is_default is False
    refuse = admin.patch(reverse("membership-detail", kwargs={"pk": second.pk}), {"is_default": False}, format="json")
    assert refuse.status_code == 400


def test_membership_input_errors_and_permissions(two_orgs, user_factory):
    admin = two_orgs.super_client(two_orgs.a.organization)
    assert post(admin, "membership-list", {}).status_code == 400
    assert post(admin, "membership-list", {"user": "00000000-0000-0000-0000-000000000000"}).status_code == 400
    assert post(admin, "membership-list", {"user": "not-a-uuid"}).status_code == 400
    nobody = two_orgs.nobody(two_orgs.a.organization)
    assert post(nobody, "membership-list", {"user": str(user_factory().pk)}).status_code == 403
    assert nobody.get(reverse("membership-list")).status_code == 403
    viewer = two_orgs.with_permissions(two_orgs.a.organization, ["users.user.view"])
    assert viewer.get(reverse("membership-list")).status_code == 200
    assert post(viewer, "membership-list", {"user": str(user_factory().pk)}).status_code == 403


# ------------------------------------------------------------------------------------------ /me/
def test_me_lists_the_callers_organizations(two_orgs, user_factory):
    user = user_factory()
    make_member(user, two_orgs.a.organization)
    make_member(user, two_orgs.b.organization, default=False)
    from core.organizations.tests.fixtures import client_for

    orgs = client_for(user).get(reverse("me")).json()["organizations"]
    assert [(o["code"], o["is_default"]) for o in orgs] == [("ORG-A", True), ("ORG-B", False)]
    assert {"id", "name_en", "name_bn", "brand_color"} <= set(orgs[0])
    nobody = client_for(user_factory()).get(reverse("me")).json()
    assert nobody["organizations"] == []
    assert [o["code"] for o in two_orgs.super_client().get(reverse("me")).json()["organizations"]] == ["ORG-A", "ORG-B"]
