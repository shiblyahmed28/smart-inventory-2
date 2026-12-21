"""Roles and role assignments through the isolation harness."""

import uuid

import pytest
from django.urls import reverse

from core.organizations.tests.factories import make_member
from core.rbac.models import Role, RoleAssignment
from tests.isolation.harness import assert_isolated

pytestmark = pytest.mark.django_db


def test_roles_are_isolated(two_orgs):
    assert_isolated(
        two_orgs,
        make_object=lambda org: Role.objects.create(organization=org, code=f"R{uuid.uuid4().hex[:6]}", name_en="R"),
        detail_url=lambda obj: reverse("role-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("role-list"),
    )


def test_role_assignments_are_isolated(two_orgs, user_factory):
    def make(org):
        user = user_factory()
        make_member(user, org)
        role = Role.objects.create(organization=org, code=f"R{uuid.uuid4().hex[:6]}", name_en="R")
        return RoleAssignment.objects.create(organization=org, user=user, role=role)

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda obj: reverse("role-assignment-detail", kwargs={"pk": obj.pk}),
        list_url=reverse("role-assignment-list"),
    )


def test_a_role_of_another_organization_cannot_be_edited_or_used(two_orgs):
    foreign = Role.objects.create(organization=two_orgs.b.organization, code="X", name_en="x")
    url = reverse("role-permissions", kwargs={"pk": foreign.pk})
    assert two_orgs.a.client.get(url).status_code == 404
    assert two_orgs.a.client.put(url, {"permissions": []}, format="json").status_code == 404
