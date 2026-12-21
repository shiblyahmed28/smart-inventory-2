"""Who receives an event: roles inside the event's scope, named users, outside addresses, private events."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from core.notifications import registry, selectors, services
from core.notifications.models import NotificationDelivery, NotificationRule
from core.notifications.registry import DefaultRule, EventContext, EventTypeDef, Text
from core.organizations.models import OrganizationMembership
from core.organizations.services import create_org_unit
from core.organizations.tests.factories import make_member
from core.organizations.tests.fixtures import grant
from core.rbac import selectors as rbac_selectors
from core.rbac.models import Role
from core.rbac.scope import Scope

pytestmark = pytest.mark.django_db

WAREHOUSE_A, WAREHOUSE_B = uuid.uuid4(), uuid.uuid4()
CODE = "testing.stock.low"


@pytest.fixture
def context():
    """What the fake event type reports; tests change `.value` to place the event in a warehouse or a unit."""

    class Holder:
        value = EventContext(data={"item": "Cable"}, warehouse_id=WAREHOUSE_A)

    definition = EventTypeDef(
        code=CODE,
        name_en="Low stock",
        name_bn="কম মজুদ",
        build=lambda payload: Holder.value,
        permission="users.user.view",
        default_rule=DefaultRule(("EMAIL",), {"roles": ["NOBODY"]}),
        templates={"en": Text("Low: {{ item }}", "{{ item }} is low"), "bn": Text("কম: {{ item }}", "{{ item }} কম")},
    )
    registry.register(definition)
    yield Holder
    registry.unregister(CODE)


@pytest.fixture
def holder(two_orgs):
    """A member holding one role in organization A; returns (user, role code)."""

    def build(scope: str = "WAREHOUSES", **extra):
        user = two_orgs.new_user()
        assignment = grant(user, two_orgs.a.organization, ["users.user.view"], scope, **extra)
        return user, assignment.role.code

    return build


@pytest.fixture
def warehouse_scopes(monkeypatch):
    """Fake warehouse ids per role code (so these tests need no warehouse rows)."""
    reach: dict[str, frozenset[uuid.UUID]] = {}
    real = rbac_selectors.scope_of_assignment

    def fake(organization_id, scope_mode, org_unit_id, role: Role, *lists, **named):
        if role.code in reach:
            return Scope(granted=True, warehouse_ids=reach[role.code])
        return real(organization_id, scope_mode, org_unit_id, role, *lists, **named)

    monkeypatch.setattr(rbac_selectors, "scope_of_assignment", fake)
    return reach


def definition_of(code: str) -> EventTypeDef:
    definition = registry.get(code)
    assert definition is not None
    return definition


def rule_for(two_orgs, recipients, channels=("EMAIL",)):
    return NotificationRule.objects.create(
        organization=two_orgs.a.organization,
        event_type=CODE,
        name="Low stock",
        channels=list(channels),
        recipients=recipients,
    )


def people(rule, context):
    found, _ = selectors.recipients(rule, definition_of(CODE), context.value)
    return {user.pk for user in found}


def test_a_role_recipient_whose_scope_lacks_the_events_warehouse_gets_nothing(
    two_orgs, context, holder, warehouse_scopes, outbox
):
    inside, inside_role = holder()
    outside, outside_role = holder()
    warehouse_scopes[inside_role] = frozenset({WAREHOUSE_A})
    warehouse_scopes[outside_role] = frozenset({WAREHOUSE_B})
    rule = rule_for(two_orgs, {"roles": [inside_role, outside_role]}, channels=("EMAIL", "IN_APP"))

    assert people(rule, context) == {inside.pk}
    services.fan_out(CODE, uuid.uuid4(), {"organization_id": str(two_orgs.a.organization.pk)})
    assert [d.recipient for d in NotificationDelivery.objects.all()] == [inside.email.lower()]
    assert not selectors.of_user(two_orgs.a.organization, outside).exists()


def test_a_warehouse_role_with_no_warehouses_yet_gets_nothing(two_orgs, context, holder):
    _, role = holder()
    assert people(rule_for(two_orgs, {"roles": [role]}), context) == set()


def test_an_organization_wide_holder_hears_about_every_warehouse(two_orgs, context, holder):
    user, role = holder("ORGANIZATION")
    assert people(rule_for(two_orgs, {"roles": [role]}), context) == {user.pk}


def test_warehouse_roles_leave_out_organization_wide_holders(two_orgs, context, holder, warehouse_scopes):
    local, local_role = holder()
    _, wide_role = holder("ORGANIZATION")
    warehouse_scopes[local_role] = frozenset({WAREHOUSE_A})
    assert people(rule_for(two_orgs, {"warehouse_roles": [local_role, wide_role]}), context) == {local.pk}


def test_a_unit_scoped_holder_hears_only_about_their_units(two_orgs, context, holder):
    organization = two_orgs.a.organization
    one = create_org_unit(None, organization, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
    two = create_org_unit(None, organization, {"code": "TWO", "name_en": "Two", "type": "DEPARTMENT", "parent": None})
    user, role = holder("ORG_UNIT", default_org_unit=one.pk)
    rule = rule_for(two_orgs, {"roles": [role]})
    context.value = EventContext(data={}, org_unit_id=one.pk)
    assert people(rule, context) == {user.pk}
    context.value = EventContext(data={}, org_unit_id=two.pk)
    assert people(rule, context) == set()
    context.value = EventContext(data={})  # an event of the organization as a whole
    assert people(rule, context) == {user.pk}


def test_an_expired_or_revoked_assignment_gets_nothing(two_orgs, context, holder):
    user, role = holder("ORGANIZATION")
    rule = rule_for(two_orgs, {"roles": [role]})
    assignments = rbac_selectors.active_assignments_of(user, two_orgs.a.organization)
    assignments.update(valid_to=timezone.localdate() - timedelta(days=1))
    assert people(rule, context) == set()
    assignments.update(valid_to=None, is_active=False)
    assert people(rule, context) == set()


def test_a_deactivated_person_or_membership_gets_nothing(two_orgs, context, holder):
    user, role = holder("ORGANIZATION")
    rule = rule_for(two_orgs, {"roles": [role], "users": [str(user.pk)]})
    OrganizationMembership.objects.filter(user=user).update(is_active=False)
    assert people(rule, context) == set()
    OrganizationMembership.objects.filter(user=user).update(is_active=True)
    user.is_active = False
    user.save()
    assert people(rule, context) == set()


def test_a_named_user_needs_the_events_permission_in_its_scope(two_orgs, context, holder, warehouse_scopes):
    allowed, allowed_role = holder()
    warehouse_scopes[allowed_role] = frozenset({WAREHOUSE_A})
    plain = two_orgs.new_user()
    make_member(plain, two_orgs.a.organization)
    rule = rule_for(two_orgs, {"users": [str(allowed.pk), str(plain.pk)]})
    assert people(rule, context) == {allowed.pk}


def test_a_named_user_of_another_organization_gets_nothing(two_orgs, context):
    rule = rule_for(two_orgs, {"users": [str(two_orgs.b.user.pk)]})
    context.value = EventContext(data={})
    assert people(rule, context) == set()


def test_outside_addresses_are_returned_as_written(two_orgs, context):
    rule = rule_for(two_orgs, {"emails": ["stores@example.invalid"]})
    assert selectors.recipients(rule, definition_of(CODE), context.value)[1] == ["stores@example.invalid"]


def test_a_private_event_reaches_only_its_person_whatever_the_rule_says(two_orgs):
    definition = registry.get("audit.login.new_device")
    assert definition is not None
    rule = NotificationRule(
        organization=two_orgs.a.organization,
        event_type=definition.code,
        recipients={"event_user": True, "emails": ["spy@example.invalid"], "roles": ["ORG_ADMIN"]},
    )
    subject = EventContext(data={}, subject_user_id=two_orgs.a.user.pk)
    found, addresses = selectors.recipients(rule, definition, subject)
    assert ([user.pk for user in found], addresses) == ([two_orgs.a.user.pk], [])


def test_an_event_type_needs_both_languages():
    with pytest.raises(ValueError, match="en and bn"):
        registry.register(
            EventTypeDef(
                code="testing.english.only",
                name_en="x",
                name_bn="x",
                build=lambda payload: None,
                default_rule=DefaultRule((), {}),
                templates={"en": Text("x", "x")},
            )
        )


def test_an_event_type_cannot_be_registered_twice_differently(context):
    with pytest.raises(ValueError, match="already registered"):
        registry.register(
            EventTypeDef(
                code=CODE,
                name_en="Other",
                name_bn="x",
                build=lambda payload: None,
                default_rule=DefaultRule((), {}),
                templates={"en": Text("x", "x"), "bn": Text("x", "x")},
            )
        )
