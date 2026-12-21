"""Every existing write of organizations, accounts and rbac leaves an audit entry (task 2 of sub-phase 2.1)."""

from datetime import date

import pytest

from core.accounts import services as accounts
from core.accounts.tests.fixtures import register_in_keycloak
from core.audit.models import AuditLog
from core.organizations import services as orgs
from core.organizations.tests.factories import make_member, make_org
from core.rbac import services as rbac

pytestmark = pytest.mark.django_db


@pytest.fixture
def root(user_factory):
    return user_factory(username="root", is_super_admin=True)


@pytest.fixture
def org():
    return make_org("COV")


def last(action: str) -> AuditLog:
    entry = AuditLog.objects.filter(action=action).order_by("-id").first()
    assert entry is not None, f"no audit entry {action}"
    return entry


def test_organization_lifecycle(root):
    organization = orgs.create_organization(root, {"code": "NEW", "name_en": "New"})
    assert last("organizations.organization.created").changes["after"]["code"] == "NEW"
    orgs.update_organization(root, organization, {"name_en": "Renamed"})
    assert last("organizations.organization.updated").changes == {
        "before": {"name_en": "New"},
        "after": {"name_en": "Renamed"},
    }
    orgs.set_organization_active(root, organization, False)
    assert last("organizations.organization.deactivated").changes["after"] == {"is_active": False}
    orgs.set_organization_active(root, organization, True)
    assert last("organizations.organization.activated").organization_id == organization.pk


def test_org_unit_lifecycle(root, org):
    parent = orgs.create_org_unit(root, org, {"code": "P", "name_en": "Parent"})
    unit = orgs.create_org_unit(root, org, {"code": "C", "name_en": "Child"})
    assert last("organizations.org_unit.created").org_unit_id == unit.pk
    orgs.update_org_unit(root, unit, {"name_en": "Child 2"})
    assert last("organizations.org_unit.updated").changes["after"] == {"name_en": "Child 2"}
    orgs.move_org_unit(root, unit, parent.pk)
    assert last("organizations.org_unit.moved").changes["after"] == {"parent": str(parent.pk)}
    orgs.set_org_unit_active(root, unit, False)
    assert last("organizations.org_unit.deactivated").actor_id == root.pk
    orgs.set_org_unit_active(root, unit, True)
    assert last("organizations.org_unit.activated").object_id == unit.pk


def test_cost_centre_lifecycle(root, org):
    unit = orgs.create_org_unit(root, org, {"code": "U", "name_en": "Unit"})
    centre = orgs.create_cost_centre(root, org, {"code": "CC1", "name_en": "One", "org_unit": unit.pk})
    assert last("organizations.cost_centre.created").org_unit_id == unit.pk
    orgs.update_cost_centre(root, centre, {"name_en": "Uno"})
    assert last("organizations.cost_centre.updated").changes["before"] == {"name_en": "One"}
    orgs.set_cost_centre_active(root, centre, False)
    last("organizations.cost_centre.deactivated")
    orgs.set_cost_centre_active(root, centre, True)
    last("organizations.cost_centre.activated")


def test_fiscal_years(root, org):
    orgs.create_fiscal_year(
        root, org, {"code": "2030-31", "start_date": date(2030, 7, 1), "end_date": date(2031, 6, 30)}
    )
    assert last("organizations.fiscal_year.created").changes["after"]["code"] == "2030-31"
    orgs.get_or_create_fiscal_year(None, org, date(2040, 8, 1))
    assert last("organizations.fiscal_year.created").actor_type == "SYSTEM"
    count = AuditLog.objects.count()
    orgs.get_or_create_fiscal_year(None, org, date(2040, 8, 2))  # already there: nothing happened, nothing to record
    assert AuditLog.objects.count() == count


def test_membership_lifecycle(root, org, user_factory):
    person = user_factory()
    membership = orgs.add_membership(root, org, person.pk, None)
    assert last("organizations.membership.created").organization_id == org.pk
    assert last("organizations.membership.default_changed").changes["after"] == {"is_default": True}
    orgs.deactivate_membership(root, membership)
    assert last("organizations.membership.deactivated").changes["after"]["is_active"] is False
    orgs.reactivate_membership(root, membership)
    last("organizations.membership.reactivated")


def test_user_lifecycle(root, org):
    unit = orgs.create_org_unit(root, org, {"code": "U", "name_en": "Unit"})
    user, _ = accounts.create_user(
        root, org, {"username": "karim", "email": "karim@example.test", "display_name": "Karim", "org_unit": unit.pk}
    )
    created = last("accounts.user.created")
    assert (created.organization_id, created.org_unit_id, created.object_id) == (org.pk, unit.pk, user.pk)
    accounts.update_user(root, org, user, {"designation": "Clerk"})
    assert last("accounts.user.updated").changes == {"before": {"designation": ""}, "after": {"designation": "Clerk"}}
    accounts.send_reset_password(root, user, organization=org)
    last("accounts.user.password_reset_sent")
    accounts.deactivate_user(root, user, organization=org)
    assert last("accounts.user.deactivated").changes["after"] == {"is_active": False}
    accounts.reactivate_user(root, user, organization=org)
    last("accounts.user.reactivated")


def test_a_refused_identity_change_leaves_no_entry(root, org, user_factory, keycloak_mock):
    from core.accounts.adapters.keycloak_admin import KeycloakAdminError
    from core.common.exceptions import ServiceUnavailable

    person = register_in_keycloak(user_factory())
    make_member(person, org)
    keycloak_mock.fail_next["update_user"] = KeycloakAdminError("down")
    with pytest.raises(ServiceUnavailable):
        accounts.update_user(root, org, person, {"email": "other@example.test"})
    assert not AuditLog.objects.filter(action="accounts.user.updated").exists()


def test_super_admin_bootstrap():
    user = accounts.create_super_admin("boss", "boss@example.test", "Boss", "temporary-value-for-test")
    entry = last("accounts.user.created")
    assert entry.object_id == user.pk and entry.changes["after"]["is_super_admin"] is True
    assert "temporary-value-for-test" not in str(entry.changes)


def test_just_in_time_provisioning_and_sync():
    claims = {"sub": "jit-1", "preferred_username": "jit", "email": "jit@example.test", "name": "Jit"}
    user = accounts.provision_user(claims)
    assert last("accounts.user.provisioned").object_id == user.pk
    accounts.provision_user({**claims, "name": "Jit Renamed"})
    assert last("accounts.user.synced").changes == {
        "before": {"display_name": "Jit"},
        "after": {"display_name": "Jit Renamed"},
    }


def test_employee_lifecycle(root, org):
    employee = accounts.create_employee(root, org, {"employee_no": "E1", "name_en": "Rahim"})
    assert last("accounts.employee.created").organization_id == org.pk
    accounts.update_employee(root, org, employee, {"designation": "Driver"})
    assert last("accounts.employee.updated").changes["after"] == {"designation": "Driver"}
    accounts.set_employee_active(root, employee, False)
    last("accounts.employee.deactivated")
    accounts.set_employee_active(root, employee, True)
    last("accounts.employee.activated")


def test_preferences(user_factory):
    person = user_factory()
    accounts.update_preferences(person, {"theme": "dark"})
    entry = last("accounts.preferences.updated")
    assert entry.changes == {"before": {"theme": "classic"}, "after": {"theme": "dark"}}
    accounts.update_preferences(person, {"theme": "dark"})  # no change, no entry
    assert AuditLog.objects.filter(action="accounts.preferences.updated").count() == 1


def test_role_lifecycle(root, org):
    role = rbac.create_role(root, org, {"code": "CLERK", "name_en": "Clerk", "permissions": ["users.user.view"]})
    assert last("rbac.role.created").changes["after"]["permissions"] == ["users.user.view"]
    rbac.update_role(root, role, {"permissions": ["users.employee.view"]})
    assert last("rbac.role.updated").changes == {
        "before": {"permissions": ["users.user.view"]},
        "after": {"permissions": ["users.employee.view"]},
    }
    rbac.set_role_active(root, role, False)
    last("rbac.role.deactivated")
    rbac.set_role_active(root, role, True)
    last("rbac.role.activated")


def test_assignment_lifecycle(root, org, user_factory):
    person = user_factory()
    make_member(person, org)
    role = rbac.create_role(root, org, {"code": "CLERK", "name_en": "Clerk", "default_scope_type": "ORGANIZATION"})
    assignment = rbac.assign_role(root, org, {"user": person.pk, "role": role.pk})
    assert last("rbac.assignment.created").object_id == assignment.pk
    rbac.update_assignment(root, assignment, {"reason": "covering leave"})
    assert last("rbac.assignment.updated").changes["after"] == {"reason": "covering leave"}
    rbac.revoke_assignment(root, assignment)
    assert last("rbac.assignment.revoked").changes["after"] == {"is_active": False}
