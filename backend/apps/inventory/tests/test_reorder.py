"""6.7: reorder events, their notifications, the expiry digest and the API."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.inventory.models import ReorderEvent, ReorderState
from apps.inventory.services import reorder, reservations, units
from apps.warehouses.models import ItemWarehousePolicy
from core.notifications import handlers
from core.notifications.adapters.email import MockEmailAdapter
from core.notifications.models import NotificationDelivery, NotificationRule
from core.notifications.services import ensure_default_rules
from core.organizations.tests.factories import make_member
from core.organizations.tests.fixtures import grant
from core.rbac import services as rbac
from core.rbac.models import Role

from .test_transfers import ALL, limited, road  # noqa: F401

pytestmark = pytest.mark.django_db
URL = "/api/v1/reorder-events/"
VIEW = "inventory.stock.view"


@pytest.fixture
def watched(road):  # noqa: F811
    world = road.world
    ItemWarehousePolicy.objects.create(
        organization=world.org, item=world.item, warehouse=world.warehouse, reorder_point=Decimal(5),
        reorder_qty=Decimal(20),
    )  # fmt: skip
    return road


def events():
    return list(ReorderEvent.objects.order_by("created_at"))


def test_raised_once_however_often_it_is_posted_and_resolved_by_a_receipt(watched, django_capture_on_commit_callbacks):
    world = watched.world
    with django_capture_on_commit_callbacks(execute=True):
        world.issue(14)  # 6 left of the 20 the fixture received
    assert events() == []
    for _ in range(3):
        with django_capture_on_commit_callbacks(execute=True):
            world.issue(1)
    (event,) = events()
    assert (event.state, event.available_at_trigger, event.reorder_qty) == (ReorderState.OPEN, 5, 20)
    reorder.acknowledge(None, world.org, event.pk)
    with django_capture_on_commit_callbacks(execute=True):
        world.issue(1)  # acknowledged is still unresolved: no second one
    assert len(events()) == 1
    with django_capture_on_commit_callbacks(execute=True):
        txn = world.receive(10).transaction
    event.refresh_from_db()
    assert (event.state, event.resolved_by_transaction_id) == (ReorderState.RESOLVED, txn.pk)
    with django_capture_on_commit_callbacks(execute=True):
        world.issue(10)
    assert [x.state for x in events()] == [ReorderState.RESOLVED, ReorderState.OPEN]


def test_reserving_counts_as_taking_and_releasing_gives_back(watched, django_capture_on_commit_callbacks):
    world = watched.world
    with django_capture_on_commit_callbacks(execute=True):
        (held,) = reservations.reserve(None, world.org, [reservations.Hold(world.a.pk, world.item.pk, Decimal(16))])
    (event,) = events()
    assert event.available_at_trigger == 4
    with django_capture_on_commit_callbacks(execute=True):
        reservations.release(None, world.org, held.pk)
    event.refresh_from_db()
    assert event.state == ReorderState.RESOLVED


def test_without_a_reorder_point_nothing_is_raised(road, django_capture_on_commit_callbacks):  # noqa: F811
    with django_capture_on_commit_callbacks(execute=True):
        road.world.receive(1)
        road.world.issue(1)
    assert events() == []


@pytest.fixture(autouse=True)
def bus():
    handlers.connect()  # tests elsewhere may have cleared the event bus
    reorder.connect()
    MockEmailAdapter.clear()


def recipients(code: str) -> set[str]:
    return set(NotificationDelivery.objects.filter(event_type=code).values_list("recipient", flat=True))


def keeper(two_orgs, name: str, warehouse) -> str:
    """A Store In-Charge of one warehouse; returns the e-mail address."""
    organization = two_orgs.a.organization
    user = two_orgs.new_user()
    user.email = f"{name}@example.test"
    user.save(update_fields=["email"])
    role = Role.objects.for_org(organization).filter(code="STORE_INCHARGE").first()
    if role is None:
        grant(user, organization, [VIEW], "WAREHOUSES", code="STORE_INCHARGE", default_warehouses=[warehouse.pk])
    else:
        make_member(user, organization, default=True)
        data = {"user": user.pk, "role": role.pk, "scope_mode": "WAREHOUSES", "warehouses": [warehouse.pk]}
        rbac.assign_role(two_orgs.a.user, organization, data)
    return user.email


def test_low_stock_mail_reaches_only_the_in_charge_of_that_warehouse(
    two_orgs, watched, django_capture_on_commit_callbacks
):
    ensure_default_rules(two_orgs.a.organization)
    mine = keeper(two_orgs, "a-incharge", watched.world.warehouse)
    keeper(two_orgs, "b-incharge", watched.far)
    with django_capture_on_commit_callbacks(execute=True):
        watched.world.issue(16)
    assert recipients("inventory.low_stock") == {mine}
    sent = [x.message for x in MockEmailAdapter.outbox if "Low stock" in x.message.subject]
    assert [x.to for x in sent] == [mine]


def test_the_daily_digest_names_the_lots_about_to_expire(
    two_orgs, road, django_capture_on_commit_callbacks  # noqa: F811
):
    ensure_default_rules(two_orgs.a.organization)
    mine = keeper(two_orgs, "a-incharge", road.world.warehouse)
    today = timezone.localdate()
    world = road.world
    milk = world.new_item("Milk", tracking_mode="LOT")
    for number, days in (("SOON", 10), ("LATER", 90)):
        data = {"item": milk.pk, "lot_no": number, "expiry_date": today + timedelta(days=days)}
        lot = units.create_lot(world.actor, world.org, data)
        world.post("RECEIPT", world.line(3, item=milk, target=world.a, lot_id=lot.pk))
    with django_capture_on_commit_callbacks(execute=True):
        assert reorder.announce_expiring(today) == 1
    (sent,) = NotificationDelivery.objects.filter(event_type="inventory.expiring")
    assert sent.recipient == mine and "SOON" in sent.body_text and "LATER" not in sent.body_text
    assert reorder.announce_expiring(today + timedelta(days=200)) == 0


def test_the_list_and_acknowledge(two_orgs, watched, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        watched.world.issue(18)
    (event,) = events()
    here = limited(two_orgs, VIEW, reorder.ACKNOWLEDGE, warehouses=[watched.world.warehouse.pk])
    away = limited(two_orgs, VIEW, reorder.ACKNOWLEDGE, warehouses=[watched.far.pk])
    viewer = limited(two_orgs, VIEW, warehouses=[watched.world.warehouse.pk])
    found = here.get(URL).json()
    assert [(x["id"], x["state"], x["available_at_trigger"]) for x in found["results"]] == [
        (str(event.pk), "OPEN", "2.000000")
    ]
    assert here.get(f"{URL}?state=NOPE").status_code == 400
    assert away.get(URL).json()["count"] == 0
    assert two_orgs.b.client.get(URL).json()["count"] == 0
    key = {"HTTP_IDEMPOTENCY_KEY": "0199a000-0000-7000-8000-000000000001"}
    one = f"{URL}{event.pk}/acknowledge/"
    assert viewer.post(one, **key).status_code == 403
    hidden = away.post(one, **key)
    assert hidden.status_code == 404
    assert two_orgs.b.client.post(one, **key).status_code == 404
    done = here.post(one, **key)
    assert done.status_code == 200 and done.json()["state"] == "ACKNOWLEDGED"
    assert done.json()["acknowledged_by_name"]
    assert here.post(one, HTTP_IDEMPOTENCY_KEY="0199a000-0000-7000-8000-000000000002").status_code == 409


def test_a_second_run_of_the_same_day_sends_nothing_more(
    two_orgs, road, django_capture_on_commit_callbacks  # noqa: F811
):
    ensure_default_rules(two_orgs.a.organization)
    keeper(two_orgs, "a-incharge", road.world.warehouse)
    today = timezone.localdate()
    world = road.world
    milk = world.new_item("Milk", tracking_mode="LOT")
    data = {"item": milk.pk, "lot_no": "SOON", "expiry_date": today + timedelta(days=5)}
    world.post(
        "RECEIPT", world.line(3, item=milk, target=world.a, lot_id=units.create_lot(world.actor, world.org, data).pk)
    )
    for _ in range(2):
        with django_capture_on_commit_callbacks(execute=True):
            reorder.announce_expiring(today)
    assert NotificationDelivery.objects.filter(event_type="inventory.expiring").count() == 1


def test_a_person_named_in_the_rule_is_mailed_if_they_see_the_stock(
    two_orgs, watched, django_capture_on_commit_callbacks
):
    ensure_default_rules(two_orgs.a.organization)
    named = two_orgs.new_user()
    named.email = "named@example.test"
    named.save(update_fields=["email"])
    grant(named, two_orgs.a.organization, [VIEW], "WAREHOUSES", default_warehouses=[watched.world.warehouse.pk])
    rule = NotificationRule.objects.for_org(two_orgs.a.organization).get(event_type="inventory.low_stock")
    rule.recipients = {"users": [str(named.pk)]}
    rule.save()
    with django_capture_on_commit_callbacks(execute=True):
        watched.world.issue(16)
    assert recipients("inventory.low_stock") == {named.email}
