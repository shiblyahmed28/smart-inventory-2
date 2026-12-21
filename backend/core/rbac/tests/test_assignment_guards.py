"""The can't-grant guard and the self-assignment block (D-008, docs/modules/rbac.md rule 3)."""

import uuid
from datetime import date

import pytest

from core.common.exceptions import ConflictError, PermissionDeniedError, ValidationFailed
from core.organizations.tests.factories import make_member, make_org
from core.rbac import selectors, services
from core.rbac.models import RoleAssignment
from core.rbac.tests.helpers import EDIT, VIEW, give, role, unit

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    return make_org("ORG-A")


@pytest.fixture
def people(user_factory, org):
    """root (super admin), sumi (a supervisor-like granter) and abul (a target)."""
    out = {name: user_factory(username=name, is_super_admin=name == "root") for name in ("root", "sumi", "abul")}
    for u in out.values():
        make_member(u, org)
    return out


def assign(actor, org, user, a_role, **data):
    return services.assign_role(actor, org, {"user": user.pk, "role": a_role.pk, **data})


def test_a_super_admin_assigns_and_the_assignment_is_recorded(people, org):
    r = role(org, "R", [VIEW])
    a = assign(people["root"], org, people["abul"], r, reason="new keeper")
    assert (a.granted_by, a.reason, a.is_active, a.scope_mode, a.organization) == (
        people["root"],
        "new keeper",
        True,
        "INHERIT",
        org,
    )


def test_nobody_assigns_themselves_a_role_not_even_a_super_admin(people, org):
    r = role(org, "R", [VIEW])
    give(people["sumi"], org, role(org, "BIG", [VIEW, EDIT, "rbac.assignment.manage"]))
    for who in ("sumi", "root"):
        with pytest.raises(PermissionDeniedError) as error:
            assign(people[who], org, people[who], r)
        assert error.value.code == "self_assignment"


def test_nobody_edits_or_revokes_their_own_assignment(people, org):
    own = give(people["sumi"], org, role(org, "BIG", [VIEW, EDIT]))
    for action in (
        lambda: services.update_assignment(people["sumi"], own, {"reason": "x"}),
        lambda: services.revoke_assignment(people["sumi"], own),
    ):
        with pytest.raises(PermissionDeniedError) as error:
            action()
        assert error.value.code == "self_assignment"
    own.refresh_from_db()
    assert own.is_active


def test_cannot_grant_a_permission_you_do_not_hold(people, org):
    give(people["sumi"], org, role(org, "SUPERVISOR", [VIEW]))
    target = role(org, "KEEPER", [VIEW, EDIT])  # EDIT is not held by sumi
    with pytest.raises(PermissionDeniedError) as error:
        assign(people["sumi"], org, people["abul"], target)
    assert error.value.code == "cannot_grant" and EDIT in error.value.message
    assert not RoleAssignment.objects.filter(user=people["abul"]).exists()
    assign(people["sumi"], org, people["abul"], role(org, "VIEWER", [VIEW]))  # a subset is fine


def test_cannot_grant_a_wider_scope_than_you_hold(people, org):
    a, b = unit(org, "A"), unit(org, "B")
    a_child = unit(org, "A1", a)
    give(people["sumi"], org, role(org, "SUP", [VIEW], "ORG_UNIT", default_org_unit=a.pk))
    keeper = role(org, "KEEPER", [VIEW], "ORG_UNIT", default_org_unit=b.pk)
    with pytest.raises(PermissionDeniedError) as error:  # inherit B: sumi has only A
        assign(people["sumi"], org, people["abul"], keeper)
    assert error.value.code == "cannot_grant"
    with pytest.raises(PermissionDeniedError):  # whole organization
        assign(people["sumi"], org, people["abul"], keeper, scope_mode="ORGANIZATION")
    ok = assign(people["sumi"], org, people["abul"], keeper, scope_mode="ORG_UNIT", org_unit=a.pk)  # override to A
    assert ok.org_unit == a
    assign(people["sumi"], org, people["abul"], keeper, scope_mode="ORG_UNIT", org_unit=a_child.pk)  # inside A


def test_an_organization_wide_granter_may_grant_any_scope_they_hold(people, org):
    a = unit(org, "A")
    give(people["sumi"], org, role(org, "ADMIN", [VIEW, EDIT], "ORGANIZATION"))
    keeper = role(org, "KEEPER", [VIEW, EDIT], "ORG_UNIT", default_org_unit=a.pk)
    assert assign(people["sumi"], org, people["abul"], keeper)
    assert assign(people["sumi"], org, people["abul"], keeper, scope_mode="ORGANIZATION")


def test_the_guard_looks_at_effective_access_so_two_roles_combine(people, org):
    a, b = unit(org, "A"), unit(org, "B")
    give(people["sumi"], org, role(org, "SA", [VIEW, EDIT], "ORG_UNIT", default_org_unit=a.pk))
    give(people["sumi"], org, role(org, "SB", [VIEW, EDIT], "ORG_UNIT", default_org_unit=b.pk))
    both = role(org, "BOTH", [VIEW, EDIT])
    assert assign(people["sumi"], org, people["abul"], both, scope_mode="ORG_UNIT", org_unit=a.pk)
    assert assign(people["sumi"], org, people["abul"], both, scope_mode="ORG_UNIT", org_unit=b.pk)


def test_a_granter_without_the_permission_in_this_organization_cannot_grant(people, org):
    other = make_org("ORG-B")
    give(people["sumi"], other, role(other, "BIG", [VIEW]))  # in the other organization only
    with pytest.raises(PermissionDeniedError):
        assign(people["sumi"], org, people["abul"], role(org, "R", [VIEW]))


def test_an_empty_role_needs_no_permissions_to_grant(people, org):
    assert assign(people["sumi"], org, people["abul"], role(org, "EMPTY", []))


def test_revoking_follows_the_same_guard(people, org):
    a, b = unit(org, "A"), unit(org, "B")
    give(people["sumi"], org, role(org, "SUP", [VIEW], "ORG_UNIT", default_org_unit=a.pk))
    in_b = give(people["abul"], org, role(org, "KEEPER", [VIEW], "ORG_UNIT", default_org_unit=b.pk))
    with pytest.raises(PermissionDeniedError):
        services.revoke_assignment(people["sumi"], in_b)  # sumi could not have granted B
    services.revoke_assignment(people["root"], in_b)
    in_b.refresh_from_db()
    assert not in_b.is_active and in_b.revoked_by == people["root"] and in_b.revoked_at
    services.revoke_assignment(people["root"], in_b)  # again: no error, nothing changes


def test_update_changes_dates_reason_and_scope_within_the_guard(people, org):
    a, b = unit(org, "A"), unit(org, "B")
    give(people["sumi"], org, role(org, "SUP", [VIEW], "ORG_UNIT", default_org_unit=a.pk))
    keeper = role(org, "KEEPER", [VIEW], "ORG_UNIT", default_org_unit=a.pk)
    a1 = assign(people["sumi"], org, people["abul"], keeper)
    services.update_assignment(people["sumi"], a1, {"valid_to": date(2030, 1, 1), "reason": "temporary"})
    a1.refresh_from_db()
    assert (a1.valid_to, a1.reason) == (date(2030, 1, 1), "temporary")
    with pytest.raises(PermissionDeniedError):
        services.update_assignment(people["sumi"], a1, {"scope_mode": "ORG_UNIT", "org_unit": b.pk})
    with pytest.raises(ValidationFailed):
        services.update_assignment(people["sumi"], a1, {"valid_from": date(2031, 1, 1)})  # after valid_to
    a1.refresh_from_db()
    assert a1.valid_from is None  # nothing was saved
    services.revoke_assignment(people["root"], a1)
    with pytest.raises(ConflictError):
        services.update_assignment(people["root"], a1, {"reason": "x"})


def test_invalid_input(people, org):
    r = role(org, "R", [VIEW])
    other = make_org("ORG-B")
    foreign_role = role(other, "R", [VIEW])
    outsider = people["abul"].__class__.objects.create(keycloak_sub="x", username="outsider")
    a = unit(org, "A")
    root, abul = people["root"], people["abul"]
    cases = [
        ({"user": uuid.uuid4(), "role": r.pk}, "user"),  # unknown
        ({"user": outsider.pk, "role": r.pk}, "user"),  # not a member of the organization
        ({"user": "garbage", "role": r.pk}, "user"),
        ({"user": abul.pk, "role": uuid.uuid4()}, "role"),
        ({"user": abul.pk, "role": foreign_role.pk}, "role"),  # another organization's role
        ({"user": abul.pk, "role": r.pk, "scope_mode": "EVERYWHERE"}, "scope_mode"),
        ({"user": abul.pk, "role": r.pk, "scope_mode": "ORG_UNIT"}, "org_unit"),  # needs a unit
        (
            {"user": abul.pk, "role": r.pk, "scope_mode": "ORGANIZATION", "org_unit": a.pk},
            "org_unit",
        ),  # unit without ORG_UNIT
        ({"user": abul.pk, "role": r.pk, "valid_from": date(2030, 2, 1), "valid_to": date(2030, 1, 1)}, "valid_to"),
    ]
    for data, field in cases:
        with pytest.raises(ValidationFailed) as error:
            services.assign_role(root, org, data)
        assert error.value.details[0]["field"] == field, data
    other_unit = unit(other, "X")
    with pytest.raises(ValidationFailed):  # another organization's unit
        services.assign_role(
            root, org, {"user": abul.pk, "role": r.pk, "scope_mode": "ORG_UNIT", "org_unit": other_unit.pk}
        )
    services.set_role_active(root, r, False)
    with pytest.raises(ValidationFailed):  # a deactivated role cannot be assigned
        services.assign_role(root, org, {"user": abul.pk, "role": r.pk})


def test_the_same_assignment_twice_conflicts(people, org):
    r = role(org, "R", [VIEW])
    assign(people["root"], org, people["abul"], r)
    with pytest.raises(ConflictError):
        assign(people["root"], org, people["abul"], r)
    assign(people["root"], org, people["abul"], r, scope_mode="ORGANIZATION")  # different scope: allowed


def test_an_assignment_takes_effect_immediately_for_the_target(people, org):
    r = role(org, "R", [VIEW])
    assert not selectors.effective_scope(people["abul"], org, VIEW)
    assign(people["root"], org, people["abul"], r)
    assert selectors.effective_scope(people["abul"], org, VIEW).granted


def test_changes_publish_domain_events_after_commit(people, org, django_capture_on_commit_callbacks):
    from core.common import events

    seen = []
    events.subscribe("rbac.assignment.created", lambda **kw: seen.append(kw))
    try:
        with django_capture_on_commit_callbacks(execute=True):
            a = assign(people["root"], org, people["abul"], role(org, "R", [VIEW]))
    finally:
        events.clear_subscribers()
        events.subscribe(
            "organizations.org_unit.changed", __import__("core.rbac.handlers", fromlist=["x"]).on_org_unit_changed
        )
    assert seen and seen[0]["assignment_id"] == a.pk and seen[0]["actor_id"] == people["root"].pk


def test_a_role_without_default_unit_needs_the_unit_on_each_assignment(people, org):
    a = unit(org, "A")
    requisitioner = role(org, "REQ", [VIEW], "ORG_UNIT")
    with pytest.raises(ValidationFailed):  # INHERIT has no unit to inherit
        assign(people["root"], org, people["abul"], requisitioner)
    given = assign(people["root"], org, people["abul"], requisitioner, scope_mode="ORG_UNIT", org_unit=a.pk)
    assert selectors.effective_scope(people["abul"], org, VIEW).org_unit_ids == {a.pk} and given.org_unit == a


def test_the_database_refuses_a_duplicate_active_assignment(people, org):
    from django.db import IntegrityError, transaction

    r = role(org, "DUP", [VIEW])
    first = assign(people["root"], org, people["abul"], r)
    with pytest.raises(IntegrityError), transaction.atomic():
        RoleAssignment.objects.create(
            organization=org, user=people["abul"], role=r, scope_mode=first.scope_mode, org_unit=first.org_unit
        )
    first.is_active = False  # a revoked assignment does not block a new one
    first.save()
    RoleAssignment.objects.create(
        organization=org, user=people["abul"], role=r, scope_mode=first.scope_mode, org_unit=first.org_unit
    )
