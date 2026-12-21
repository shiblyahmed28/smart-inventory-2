"""Statuses, reasons, the event types and the setting that 5.1 registers; each organization sees only its own."""

from __future__ import annotations

import pytest

from apps.inventory import selectors
from apps.inventory.models import AdjustmentReason, InventoryStatus, StatusCode
from apps.inventory.services import defaults
from core.common import events
from core.notifications import registry as event_registry
from core.settings_registry import registry as settings_registry

pytestmark = pytest.mark.django_db


def test_the_nine_system_statuses_exist_with_their_flags(org):
    assert defaults.ensure_default_statuses(org) == 10
    rows = {s.code: s for s in selectors.statuses(org)}
    assert set(rows) == {c.value for c in StatusCode}
    assert [code for code, s in rows.items() if s.available_for_issue] == ["AVAILABLE"]
    assert {code for code, s in rows.items() if not s.counts_as_stock} == {"LOST", "DISPOSED"}
    assert all(s.is_system and s.name_en and s.name_bn for s in rows.values())


def test_seeding_twice_changes_nothing_and_keeps_edits(org):
    defaults.ensure_defaults(org)
    reason = AdjustmentReason.objects.for_org(org).get(code="OTHER")
    reason.name_en = "Anything else"
    reason.deactivate()
    assert defaults.ensure_defaults(org) == 0
    reason.refresh_from_db()
    assert reason.name_en == "Anything else" and not reason.is_active
    assert "OTHER" not in {r.code for r in selectors.adjustment_reasons(org)}
    assert "OTHER" in {r.code for r in selectors.adjustment_reasons(org, active_only=False)}


def test_an_organization_may_add_a_status_of_its_own(org):
    defaults.ensure_defaults(org)
    InventoryStatus.objects.create(organization=org, code="ON_LOAN", name_en="On loan", counts_as_stock=True)
    on_loan = selectors.status_by_code(org, "ON_LOAN")
    assert on_loan is not None and on_loan.is_system is False
    assert selectors.statuses(org).count() == 11


def test_stock_that_does_not_count_cannot_be_issuable(org):
    from django.db import IntegrityError, transaction

    with pytest.raises(IntegrityError, match="inventory_status_issuable_counts"), transaction.atomic():
        InventoryStatus.objects.create(
            organization=org, code="GHOST", name_en="Ghost", counts_as_stock=False, available_for_issue=True
        )


def test_organizations_never_see_each_others_rows(two_orgs):
    a, b = two_orgs.a.organization, two_orgs.b.organization
    defaults.ensure_defaults(a)
    assert selectors.statuses(b).count() == 0 and selectors.adjustment_reasons(b).count() == 0
    defaults.ensure_defaults(b)
    assert selectors.statuses(a).count() == selectors.statuses(b).count() == 10
    assert not set(selectors.statuses(a).values_list("pk", flat=True)) & set(
        selectors.statuses(b).values_list("pk", flat=True)
    )
    available = selectors.status_by_code(a, "AVAILABLE")
    assert available is not None and available.organization_id == a.pk


def test_a_new_organization_gets_its_defaults_through_the_event(two_orgs, django_capture_on_commit_callbacks):
    from apps.inventory.handlers import on_organization_created

    events.subscribe("organizations.organization.created", on_organization_created)
    org = two_orgs.b.organization
    assert selectors.statuses(org).count() == 0
    with django_capture_on_commit_callbacks(execute=True):
        events.publish("organizations.organization.created", organization_id=org.pk)
    assert selectors.statuses(org).count() == 10 and selectors.adjustment_reasons(org).count() == 8


def test_the_negative_stock_setting_is_registered_off_by_default(org, warehouse):
    from core.settings_registry import selectors as settings_selectors

    definition = settings_registry.definition("inventory.allow_negative_stock")
    assert definition.default is False
    assert {level.name for level in definition.levels} >= {"ORGANIZATION", "WAREHOUSE"}
    assert settings_selectors.get("inventory.allow_negative_stock", org=org, warehouse=warehouse) is False


def test_one_warehouse_can_be_allowed_to_go_negative_alone(actor, org, warehouse, make_warehouse):
    from core.settings_registry import selectors as settings_selectors
    from core.settings_registry import services as settings_services

    other = make_warehouse("WH-B")
    settings_services.set_value(
        actor, "inventory.allow_negative_stock", True, organization=org, warehouse_id=warehouse.pk
    )
    assert settings_selectors.get("inventory.allow_negative_stock", org=org, warehouse=warehouse) is True
    assert settings_selectors.get("inventory.allow_negative_stock", org=org, warehouse=other) is False


def event_type(code: str) -> event_registry.EventTypeDef:
    definition = event_registry.get(code)
    assert definition is not None, code
    return definition


def test_the_inventory_event_types_are_registered_in_both_languages():
    for code in ("inventory.posted", "inventory.reversed", "inventory.negative_stock_warning"):
        definition = event_registry.get(code)
        assert definition is not None, code
        assert {"en", "bn"} <= set(definition.templates)
    assert event_type("inventory.posted").default_rule.enabled is False  # one per posting: off until wanted
    assert event_type("inventory.reversed").default_rule.enabled is True


def test_the_event_context_names_the_transaction_and_its_warehouse(make_draft, org, warehouse):
    txn = make_draft()
    context = event_type("inventory.reversed").build({"organization_id": str(org.pk), "transaction_id": str(txn.pk)})
    assert context is not None and context.data["number"] == txn.number and context.warehouse_id == warehouse.pk
    assert (
        event_type("inventory.posted").build(
            {"organization_id": str(org.pk), "transaction_id": "00000000-0000-0000-0000-000000000000"}
        )
        is None
    )


def test_another_organizations_transaction_gives_no_context(make_draft, two_orgs):
    txn = make_draft()
    assert (
        event_type("inventory.posted").build(
            {"organization_id": str(two_orgs.b.organization.pk), "transaction_id": str(txn.pk)}
        )
        is None
    )


def test_the_default_rules_follow_the_flag(org):
    from core.notifications import services as notifications
    from core.notifications.models import NotificationRule

    notifications.ensure_default_rules(org)
    rules = {r.event_type: r for r in NotificationRule.objects.for_org(org).filter(event_type__startswith="inventory.")}
    assert rules["inventory.posted"].is_active is False
    assert rules["inventory.reversed"].is_active is True and rules["inventory.negative_stock_warning"].is_active is True


def test_seed_demo_gives_every_organization_its_statuses_and_reasons_once(two_orgs):
    from core.common.seeding import SeedContext, seeders

    (seeder,) = seeders("inventory")
    first = seeder.run(SeedContext(profile="demo"))
    second = seeder.run(SeedContext(profile="demo"))
    assert first.created == 18 * 2 and first.existing == 0  # two organizations, 10 statuses + 8 reasons each
    assert second.created == 0 and second.existing == 36
    assert seeder.reset is not None and seeder.reset(SeedContext(profile="demo")) == 36
