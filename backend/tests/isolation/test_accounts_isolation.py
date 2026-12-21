"""Users and employees through the isolation harness."""

import uuid

import pytest
from django.urls import reverse

from core.accounts.models import Employee
from core.organizations.tests.factories import make_member
from tests.isolation.harness import assert_isolated

pytestmark = pytest.mark.django_db


def test_employees_are_isolated(two_orgs):
    assert_isolated(
        two_orgs,
        make_object=lambda org: Employee.objects.create(
            organization=org, employee_no=f"E{uuid.uuid4().hex[:6]}", name_en="E"
        ),
        detail_url=lambda obj: reverse("employee-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("employee-list"),
    )


def test_users_are_isolated(two_orgs, user_factory):
    def make(org):
        user = user_factory()
        make_member(user, org, default=False)
        return user

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda obj: reverse("user-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("user-list"),
    )


def test_a_user_who_belongs_to_both_organizations_is_visible_in_both(two_orgs, user_factory):
    shared = user_factory(username="shared")
    make_member(shared, two_orgs.a.organization)
    make_member(shared, two_orgs.b.organization, default=False)
    url = reverse("user-detail", kwargs={"pk": shared.pk})
    assert two_orgs.a.client.get(url).status_code == 200 and two_orgs.b.client.get(url).status_code == 200
