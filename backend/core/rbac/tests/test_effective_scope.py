from datetime import timedelta

import pytest
from django.utils import timezone

from core.organizations import services as org_services
from core.organizations.tests.factories import make_member, make_org
from core.rbac import selectors, services
from core.rbac.scope import NO_ACCESS
from core.rbac.tests.helpers import EDIT, VIEW, give, role, unit

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    return make_org("ORG-A")


@pytest.fixture
def user(user_factory, org):
    u = user_factory(username="abul")
    make_member(u, org)
    return u


def scope(user, org, perm=VIEW):
    return selectors.effective_scope(user, org, perm)


def test_no_assignment_means_not_granted(user, org):
    assert scope(user, org) == NO_ACCESS and not scope(user, org)


def test_organization_scope_reaches_everything(user, org):
    give(user, org, role(org, "ADMIN", [VIEW], "ORGANIZATION"))
    s = scope(user, org)
    assert s.granted and s.everything and s.includes_unit(None)


def test_a_user_with_two_roles_gets_the_union(user, org):
    a, b, c = unit(org, "A"), unit(org, "B"), unit(org, "C")
    a_child = unit(org, "A1", a)
    give(user, org, role(org, "R1", [VIEW], "ORG_UNIT", default_org_unit=a.pk))
    give(user, org, role(org, "R2", [VIEW, EDIT], "ORG_UNIT", default_org_unit=b.pk))
    view = scope(user, org, VIEW)
    assert view.org_unit_ids == {a.pk, a_child.pk, b.pk} and not view.everything  # union, with A's descendants
    assert c.pk not in view.org_unit_ids
    assert scope(user, org, EDIT).org_unit_ids == {b.pk}  # only R2 has EDIT
    assert not scope(user, org, "rbac.role.view")  # a permission neither role has


def test_a_wider_assignment_swallows_a_narrower_one(user, org):
    a = unit(org, "A")
    give(user, org, role(org, "R1", [VIEW], "ORG_UNIT", default_org_unit=a.pk))
    give(user, org, role(org, "R2", [VIEW], "ORGANIZATION"))
    assert scope(user, org).everything


def test_inherit_versus_override(user, org):
    a, b = unit(org, "A"), unit(org, "B")
    keeper = role(org, "KEEPER", [VIEW], "ORG_UNIT", default_org_unit=a.pk)
    give(user, org, keeper)  # INHERIT: A
    assert scope(user, org).org_unit_ids == {a.pk}
    give(user, org, keeper, scope_mode="ORG_UNIT", org_unit=b.pk)  # override: B as well
    assert scope(user, org).org_unit_ids == {a.pk, b.pk}
    give(
        user, org, role(org, "R3", [EDIT], "ORGANIZATION"), scope_mode="ORG_UNIT", org_unit=a.pk
    )  # override beats role
    assert scope(user, org, EDIT).org_unit_ids == {a.pk} and not scope(user, org, EDIT).everything


def test_an_empty_warehouse_list_grants_the_permission_with_nothing_in_reach(user, org):
    give(user, org, role(org, "KEEPER", [VIEW], "WAREHOUSES"))
    s = scope(user, org)
    assert s.granted and not s.everything and not s.org_unit_ids and not s.warehouse_ids


def test_an_expired_assignment_is_ignored(user, org):
    today = timezone.localdate()
    r = role(org, "R", [VIEW])
    give(user, org, r, valid_from=today - timedelta(days=10), valid_to=today - timedelta(days=1))
    assert not scope(user, org)


def test_validity_dates_are_inclusive_and_future_assignments_wait(user, org):
    today = timezone.localdate()
    r1, r2, r3 = role(org, "R1", [VIEW]), role(org, "R2", [EDIT]), role(org, "R3", [ROLE_VIEW_CODE])
    give(user, org, r1, valid_to=today)  # last day: still valid
    give(user, org, r2, valid_from=today)  # first day: already valid
    give(user, org, r3, valid_from=today + timedelta(days=1))  # tomorrow: not yet
    assert scope(user, org, VIEW) and scope(user, org, EDIT) and not scope(user, org, ROLE_VIEW_CODE)


ROLE_VIEW_CODE = "rbac.role.view"


def test_the_cache_does_not_outlive_midnight(user, org, monkeypatch):
    today = timezone.localdate()
    give(user, org, role(org, "R", [VIEW]), valid_to=today)
    assert scope(user, org)
    monkeypatch.setattr(timezone, "localdate", lambda: today + timedelta(days=1))  # the next day, same cache
    assert not scope(user, org)


def test_revoked_assignments_and_deactivated_roles_grant_nothing(user, org):
    boss = give_boss(user)
    r = role(org, "R", [VIEW])
    assignment = give(user, org, r)
    assert scope(user, org)
    services.revoke_assignment(boss, assignment)
    assert not scope(user, org)
    other = give(user, org, role(org, "R2", [VIEW]))
    assert scope(user, org)
    services.set_role_active(boss, other.role, False)
    assert not scope(user, org)
    services.set_role_active(boss, other.role, True)
    assert scope(user, org)


def give_boss(user):
    from core.accounts.models import User

    return User.objects.get_or_create(username="boss", defaults={"keycloak_sub": "boss-sub", "is_super_admin": True})[0]


def test_assignments_of_another_organization_do_not_count(user, org):
    other = make_org("ORG-B")
    give(user, other, role(other, "R", [VIEW]))
    assert not scope(user, org)
    assert scope(user, other)


def test_an_inactive_user_has_no_access_and_a_super_admin_has_all(user, org, user_factory):
    give(user, org, role(org, "R", [VIEW]))
    user.is_active = False
    user.save()
    assert not scope(user, org)
    root = user_factory(username="root", is_super_admin=True)
    assert scope(root, org, "anything.at.all").everything
    root.is_active = False
    assert not scope(root, org)


def test_removing_an_assignment_changes_effective_scope_on_the_next_call(user, org):
    boss = give_boss(user)
    assignment = give(user, org, role(org, "R", [VIEW]))
    assert scope(user, org).everything  # now cached
    services.revoke_assignment(boss, assignment)
    assert not scope(user, org)  # the very next call


def test_the_cache_is_real_and_the_version_bump_is_what_refreshes_it(user, org):
    assignment = give(user, org, role(org, "R", [VIEW]))
    assert scope(user, org)
    type(assignment).objects.filter(pk=assignment.pk).update(is_active=False)  # behind the services' back
    assert scope(user, org)  # still the cached answer: proves the cache is used
    selectors.bump_rbac_version(org)
    assert not scope(user, org)


def test_each_organization_has_its_own_version(user, org):
    other = make_org("ORG-B")
    v1, w1 = selectors.rbac_version(org), selectors.rbac_version(other)
    selectors.bump_rbac_version(org)
    assert selectors.rbac_version(org) != v1 and selectors.rbac_version(other) == w1


def test_changing_the_unit_tree_refreshes_cached_scopes(user, org, django_capture_on_commit_callbacks):
    boss = give_boss(user)
    a, b = unit(org, "A"), unit(org, "B")
    give(user, org, role(org, "R", [VIEW], "ORG_UNIT", default_org_unit=a.pk))
    assert scope(user, org).org_unit_ids == {a.pk}
    with django_capture_on_commit_callbacks(execute=True):
        org_services.move_org_unit(boss, b, a.pk)  # B moves under A
    assert scope(user, org).org_unit_ids == {a.pk, b.pk}
    with django_capture_on_commit_callbacks(execute=True):
        org_services.set_org_unit_active(boss, b, False)
    assert scope(user, org).org_unit_ids == {a.pk}
    with django_capture_on_commit_callbacks(execute=True):
        child = org_services.create_org_unit(boss, org, {"code": "A2", "name_en": "A2", "parent": a.pk})
    assert scope(user, org).org_unit_ids == {a.pk, child.pk}


def test_an_inactive_unit_gives_an_empty_scope(user, org):
    a = unit(org, "A")
    give(user, org, role(org, "R", [VIEW], "ORG_UNIT", default_org_unit=a.pk))
    a.is_active = False
    a.save()
    selectors.bump_rbac_version(org)
    s = scope(user, org)
    assert s.granted and not s.org_unit_ids


def test_per_request_memo_computes_once(user, org, django_assert_num_queries):
    give(user, org, role(org, "R", [VIEW]))
    token = selectors._request_memo.set({})
    try:
        selectors.rbac_version(org)
        scope(user, org)  # fills the memo (and the shared cache)
        with django_assert_num_queries(0):
            for code in (VIEW, EDIT, ROLE_VIEW_CODE):
                scope(user, org, code)
        selectors.bump_rbac_version(org)  # a change inside the request clears the memo
        assert selectors._request_memo.get() == {}
    finally:
        selectors._request_memo.reset(token)
