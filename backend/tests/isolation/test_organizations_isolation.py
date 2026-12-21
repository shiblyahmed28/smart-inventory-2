"""The 1.1 endpoints through the isolation harness."""

import uuid

import pytest
from django.urls import reverse

from core.organizations.models import CostCentre, FiscalYear, OrganizationMembership, OrgUnit
from tests.isolation.harness import assert_isolated

pytestmark = pytest.mark.django_db


def test_org_units_are_isolated(two_orgs):
    assert_isolated(
        two_orgs,
        make_object=lambda org: OrgUnit.objects.create(
            organization=org, code=f"U{uuid.uuid4().hex[:6]}", name_en="Unit"
        ),
        detail_url=lambda obj: reverse("org-unit-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("org-unit-list"),
    )


def test_cost_centres_are_isolated(two_orgs):
    assert_isolated(
        two_orgs,
        make_object=lambda org: CostCentre.objects.create(
            organization=org, code=f"C{uuid.uuid4().hex[:6]}", name_en="CC"
        ),
        detail_url=lambda obj: reverse("cost-centre-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("cost-centre-list"),
    )


def test_fiscal_years_are_isolated(two_orgs):
    from datetime import date, timedelta

    counter = iter(range(2000, 3000))

    def make(org):
        year = next(counter)
        return FiscalYear.objects.create(
            organization=org,
            code=str(year),
            start_date=date(year, 1, 1),
            end_date=date(year, 1, 1) + timedelta(days=364),
        )

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda obj: reverse("fiscal-year-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("fiscal-year-list"),
    )


def test_memberships_are_isolated(two_orgs, user_factory):
    def make(org):
        return OrganizationMembership.objects.create(user=user_factory(), organization=org)

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda obj: reverse("membership-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("membership-list"),
    )


def test_an_organization_of_someone_else_is_404_and_absent_from_the_list(two_orgs):
    url = reverse("organization-detail", kwargs={"pk": two_orgs.b.organization.pk})
    assert two_orgs.a.client.get(url).status_code == 404
    listed = two_orgs.a.client.get(reverse("organization-list")).json()["results"]
    assert [row["code"] for row in listed] == ["ORG-A"]


def test_the_unit_tree_never_contains_another_organizations_units(two_orgs):
    OrgUnit.objects.create(organization=two_orgs.a.organization, code="A1", name_en="A unit")
    OrgUnit.objects.create(organization=two_orgs.b.organization, code="B1", name_en="B unit")
    tree = two_orgs.a.client.get(reverse("org-unit-tree")).json()
    assert [node["code"] for node in tree] == ["A1"]


def test_a_unit_of_another_organization_cannot_be_used_as_parent_or_cost_centre_unit(two_orgs):
    foreign = OrgUnit.objects.create(organization=two_orgs.b.organization, code="B1", name_en="B unit")
    admin = two_orgs.super_client(two_orgs.a.organization)
    res = admin.post(reverse("org-unit-list"), {"code": "A2", "name_en": "x", "parent": str(foreign.pk)}, format="json")
    assert res.status_code == 400 and res.json()["error"]["details"][0]["field"] == "parent"
    res = admin.post(
        reverse("cost-centre-list"), {"code": "CC1", "name_en": "x", "org_unit": str(foreign.pk)}, format="json"
    )
    assert res.status_code == 400 and res.json()["error"]["details"][0]["field"] == "org_unit"
