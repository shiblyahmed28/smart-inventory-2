"""Phase 1 review B2: users are global, so one organization's admin may not rewrite a person who also belongs to another
organization, nor a colleague who holds more than they do."""

import pytest

from core.accounts import services
from core.accounts.tests.fixtures import register_in_keycloak
from core.common.exceptions import PermissionDeniedError
from core.organizations import services as org_services
from core.organizations.models import OrganizationMembership
from core.organizations.tests.factories import make_member, make_org
from core.rbac.tests.helpers import EDIT, VIEW, give, role, unit

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(user_factory):
    a, b = make_org("ORG-A"), make_org("ORG-B")
    root = user_factory(username="root", is_super_admin=True)
    admin_a = user_factory(username="admin_a")
    shared = register_in_keycloak(user_factory(username="shared", email="shared@x.test"))
    local = register_in_keycloak(user_factory(username="local", email="local@x.test"))
    for user, org in ((admin_a, a), (shared, a), (shared, b), (local, a)):
        make_member(user, org, default=not OrganizationMembership.objects.filter(user=user).exists())
    give(admin_a, a, role(a, "ADM", [VIEW, EDIT, "users.user.reset_password"]))
    return {"a": a, "b": b, "root": root, "admin": admin_a, "shared": shared, "local": local}


def test_an_admin_cannot_rewrite_deactivate_or_reset_a_user_of_another_organization_too(world):
    w = world
    for call in (
        lambda: services.update_user(w["admin"], w["a"], w["shared"], {"email": "me@evil.test"}),
        lambda: services.deactivate_user(w["admin"], w["shared"], organization=w["a"]),
        lambda: services.send_reset_password(w["admin"], w["shared"], organization=w["a"]),
    ):
        with pytest.raises(PermissionDeniedError) as error:
            call()
        assert error.value.code == "shared_user"
    w["shared"].refresh_from_db()
    assert w["shared"].email == "shared@x.test" and w["shared"].is_active


def test_a_super_admin_may_manage_a_shared_user_and_an_admin_a_local_one(world):
    w = world
    services.update_user(w["root"], w["a"], w["shared"], {"email": "new@x.test"})
    services.update_user(w["admin"], w["a"], w["local"], {"email": "other@x.test"})
    services.send_reset_password(w["admin"], w["local"], organization=w["a"])
    services.deactivate_user(w["admin"], w["local"], organization=w["a"])


def test_without_an_organization_a_normal_admin_is_refused(world):
    with pytest.raises(PermissionDeniedError):
        services.deactivate_user(world["admin"], world["local"])


def test_an_admin_cannot_pull_a_user_of_another_organization_into_theirs(world, user_factory):
    w = world
    outsider = register_in_keycloak(user_factory(username="outsider"))
    make_member(outsider, w["b"])
    with pytest.raises(PermissionDeniedError):
        org_services.add_membership(w["admin"], w["a"], outsider.pk, None)
    assert not OrganizationMembership.objects.filter(user=outsider, organization=w["a"]).exists()
    org_services.add_membership(w["root"], w["a"], outsider.pk, None)  # the super admin may


def test_an_admin_cannot_change_the_default_organization_of_a_shared_user(world):
    w = world
    membership = OrganizationMembership.objects.get(user=w["shared"], organization=w["b"])
    with pytest.raises(PermissionDeniedError):
        org_services.set_default_membership(w["admin"], membership)


def test_a_unit_scoped_user_editor_cannot_take_over_a_colleague_who_holds_more(world, user_factory):
    w = world
    a1 = unit(w["a"], "U1")
    sumi = user_factory(username="sumi")
    give(
        sumi,
        w["a"],
        role(w["a"], "UNITADM", [VIEW, EDIT, "users.user.reset_password"], "ORG_UNIT", default_org_unit=a1.pk),
    )
    boss = register_in_keycloak(user_factory(username="bigboss", email="big@x.test"))
    give(boss, w["a"], role(w["a"], "BIG", [VIEW, EDIT], "ORGANIZATION"))
    with pytest.raises(PermissionDeniedError) as error:
        services.update_user(sumi, w["a"], boss, {"email": "sumi@evil.test"})
    assert error.value.code == "cannot_grant"
    with pytest.raises(PermissionDeniedError):
        services.send_reset_password(sumi, boss, organization=w["a"])


# ---- re-review S1/S2 -----------------------------------------------------------------------------------------
def test_a_membership_that_is_inactive_elsewhere_still_makes_a_user_shared(world):
    w = world
    OrganizationMembership.objects.filter(user=w["shared"], organization=w["b"]).update(is_active=False)
    with pytest.raises(PermissionDeniedError) as error:
        services.update_user(w["admin"], w["a"], w["shared"], {"email": "me@evil.test"})
    assert error.value.code == "shared_user"


def test_a_normal_admin_cannot_reactivate_a_membership_of_a_shared_user(world):
    w = world
    membership = OrganizationMembership.objects.get(user=w["shared"], organization=w["a"])
    org_services.deactivate_membership(w["root"], membership)
    with pytest.raises(PermissionDeniedError):
        org_services.reactivate_membership(w["admin"], membership)


def test_deactivating_a_membership_follows_the_same_guards_as_deactivating_the_user(world, user_factory):
    w = world
    a1 = unit(w["a"], "U1")
    sumi = user_factory(username="sumi")
    give(sumi, w["a"], role(w["a"], "UNITADM", [VIEW, EDIT], "ORG_UNIT", default_org_unit=a1.pk))
    boss = register_in_keycloak(user_factory(username="bigboss", email="big@x.test"))
    give(boss, w["a"], role(w["a"], "BIG", [VIEW, EDIT], "ORGANIZATION"))
    boss_membership = OrganizationMembership.objects.get(user=boss, organization=w["a"])
    with pytest.raises(PermissionDeniedError):
        org_services.deactivate_membership(sumi, boss_membership)
    own = OrganizationMembership.objects.get(user=sumi, organization=w["a"])
    with pytest.raises(PermissionDeniedError):
        org_services.deactivate_membership(sumi, own)
    local_membership = OrganizationMembership.objects.get(user=w["local"], organization=w["a"])
    org_services.deactivate_membership(w["admin"], local_membership)  # an ordinary local member: allowed
