from io import StringIO

import pytest
from django.core.management import call_command

from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin
from core.accounts.models import User
from core.organizations.models import Organization, OrganizationMembership
from core.rbac import selectors, services
from core.rbac.default_roles import TEMPLATES
from core.rbac.models import Role, RoleAssignment

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Test-only-9x!")
    MockKeycloakAdmin.clear()


def seed():
    out = StringIO()
    call_command("seed_demo", stdout=out)
    return out.getvalue()


def org(code="SPECTRUM-DEMO"):
    return Organization.objects.get(code=code)


def test_every_demo_organization_gets_the_standard_roles():
    seed()
    for code in ("SPECTRUM-DEMO", "DEMO-2"):
        roles = Role.objects.for_org(org(code))
        assert set(roles.values_list("code", flat=True)) == {t.code for t in TEMPLATES}
        assert all(r.is_system and not r.is_customized and r.name_bn for r in roles)
    admin = Role.objects.for_org(org()).get(code="ORG_ADMIN")
    assert set(selectors.role_permission_codes(admin)) == set(__import__("core.rbac.registry", fromlist=["x"]).codes())


def test_demo_users_have_membership_and_the_assignment_from_the_manual():
    seed()
    spectrum = org()
    expect = {
        "orgadmin": "ORG_ADMIN", "nazrul": "STORE_INCHARGE", "abul": "STORE_KEEPER", "moinal": "STORE_KEEPER",
        "hossain": "STORE_KEEPER", "kamrul": "STORE_KEEPER", "sumi": "SUPERVISOR", "rahima": "REQUISITIONER",
        "mgmt": "MANAGEMENT", "guard": "GATE_GUARD",
    }  # fmt: skip
    for username, role_code in expect.items():
        user = User.objects.get(username=username)
        assert OrganizationMembership.objects.filter(
            user=user, organization=spectrum, is_active=True, is_default=True
        ).exists()
        assert RoleAssignment.objects.get(user=user, organization=spectrum, is_active=True).role.code == role_code
    demo2 = User.objects.get(username="demo2admin")
    assert RoleAssignment.objects.get(user=demo2).organization.code == "DEMO-2"
    assert not RoleAssignment.objects.filter(user__username="superadmin").exists()  # a flag, not a role
    assert User.objects.get(username="superadmin").is_super_admin


def test_demo_users_scope_matches_the_manual():
    seed()
    spectrum = org()
    ho = selectors.effective_scope(User.objects.get(username="nazrul"), spectrum, "users.user.view")
    assert ho.granted and not ho.everything  # Head Office unit (warehouses WH-A, WH-C arrive with 4.2)
    assert len(ho.org_unit_ids) == 3  # HO + Accounts + ICT
    assert selectors.effective_scope(User.objects.get(username="orgadmin"), spectrum, "users.user.view").everything
    assert not selectors.effective_scope(User.objects.get(username="abul"), spectrum, "users.user.view").granted
    assert not selectors.effective_scope(
        User.objects.get(username="orgadmin"), org("DEMO-2"), "users.user.view"
    ).granted
    assert selectors.effective_scope(
        User.objects.get(username="demo2admin"), org("DEMO-2"), "users.user.view"
    ).everything
    assert not selectors.effective_scope(User.objects.get(username="demo2admin"), spectrum, "users.user.view").granted


def test_seeding_twice_changes_nothing():
    seed()
    counts = (
        Role.objects.count(),
        RoleAssignment.objects.count(),
        OrganizationMembership.objects.count(),
        User.objects.count(),
    )
    assert "created 0" in seed().split("seed rbac")[1].splitlines()[0]
    assert counts == (
        Role.objects.count(),
        RoleAssignment.objects.count(),
        OrganizationMembership.objects.count(),
        User.objects.count(),
    )


def test_reseeding_tops_up_roles_nobody_edited_and_leaves_edited_ones_alone(monkeypatch):
    seed()
    spectrum = org()
    keeper = Role.objects.for_org(spectrum).get(code="STORE_KEEPER")
    admin = Role.objects.for_org(spectrum).get(code="ORG_ADMIN")
    root = User.objects.get(username="superadmin")
    services.update_role(root, keeper, {"permissions": ["users.user.view"]})  # an admin edited this one
    from core.rbac import registry
    from core.rbac.registry import PermissionDef, register

    monkeypatch.setattr(registry, "_registry", dict(registry._registry))
    register("demo", PermissionDef("demo.thing.do", "Do", "করা"))  # a later phase registers a new code
    seed()
    assert "demo.thing.do" in selectors.role_permission_codes(admin)  # "*" picks it up
    assert selectors.role_permission_codes(keeper) == ["users.user.view"]  # edited: untouched


def test_seed_creates_the_permission_table():
    seed()
    from core.rbac.models import Permission

    assert Permission.objects.filter(code="rbac.assignment.manage", is_sensitive=True).exists()


def test_the_demo_has_one_person_in_two_organizations_for_the_switcher_and_the_shared_user_rules():
    from core.organizations.models import OrganizationMembership

    call_command("seed_demo", stdout=StringIO())
    memberships = OrganizationMembership.objects.filter(user__username="orgadmin", is_active=True)
    assert sorted(m.organization.code for m in memberships) == ["DEMO-2", "SPECTRUM-DEMO"]
    assert memberships.filter(is_default=True).count() == 1
