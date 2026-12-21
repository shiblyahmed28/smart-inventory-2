"""5.4: lots, serialized units with OIDs, nesting and the official location."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.inventory import selectors
from apps.inventory.models import InventoryBalance, InventoryIdentifier, InventoryLot, InventoryUnit
from apps.inventory.services import identifiers, units
from apps.inventory.services.posting import reverse_transaction
from core.common.exceptions import ConflictError, NotFoundError, UnprocessableError, ValidationFailed
from core.settings_registry import services as settings_services

from .world import build_world

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


@pytest.fixture
def laptop(world):
    return world.new_item("Laptop", tracking_mode="SERIALIZED")


def unit_of(txn) -> InventoryUnit:
    return InventoryUnit.objects.get(pk=txn.lines.get().unit_id)


def receive_unit(world, item, **extra) -> InventoryUnit:
    return unit_of(world.receive(1, item=item, **extra).transaction)


def issue_unit(world, unit, frm=None):
    return world.post("ISSUE", world.line(1, item=unit.item, source=frm or world.a, unit_id=unit.pk))


def receive_again(world, unit):
    return world.post("RECEIPT", world.line(1, item=unit.item, target=world.a, unit_id=unit.pk))


def in_stock(world, unit) -> list:
    return list(InventoryBalance.objects.filter(organization=world.org, unit=unit, on_hand__gt=0))


def refused(error_type, code, call):
    with pytest.raises(error_type) as error:
        call()
    found = error.value.details[0]["code"] if error.value.details else error.value.code
    assert code in (found, error.value.code), found


def test_a_serialized_receipt_of_three_creates_three_oids_of_one_each(world, laptop):
    txn = world.post("RECEIPT", *[world.line(1, item=laptop, target=world.a) for _ in range(3)]).transaction
    made = list(InventoryUnit.objects.for_org(world.org).order_by("oid"))
    year = made[0].oid.split("-")[1]
    assert [x.oid for x in made] == [f"INV-{year}-{n:06d}" for n in (1, 2, 3)]
    assert [len(in_stock(world, x)) for x in made] == [1, 1, 1]
    assert {in_stock(world, x)[0].on_hand for x in made} == {1}
    assert {x.current_location_id for x in made} == {world.a.pk}
    assert {line.unit_id for line in txn.lines.all()} == {x.pk for x in made}
    codes = InventoryIdentifier.objects.for_org(world.org).filter(target_type="UNIT", is_internal=True)
    assert sorted(x.value for x in codes) == [x.oid for x in made]
    assert selectors.ledger_mismatches() == []


def test_the_oid_prefix_is_a_setting(world, laptop):
    settings_services.set_value(world.actor, "inventory.oid_prefix", "SPEC", organization=world.org)
    assert re.fullmatch(r"SPEC-\d{4}-000001", receive_unit(world, laptop).oid)
    with pytest.raises(ValidationFailed):
        settings_services.set_value(world.actor, "inventory.oid_prefix", "a b", organization=world.org)


def test_a_serialized_line_is_one_unit_and_only_receipts_create_them(world, laptop):
    refused(ValidationFailed, "serialized_qty", lambda: world.receive(2, item=laptop))
    refused(ValidationFailed, "unit_required", lambda: world.issue(1, item=laptop))
    unit = receive_unit(world, laptop)
    refused(
        ValidationFailed,
        "not_serialized",
        lambda: world.post("RECEIPT", world.line(1, target=world.a, unit_id=unit.pk)),
    )
    refused(UnprocessableError, "unit_in_stock", lambda: receive_again(world, unit))
    with pytest.raises(NotFoundError):
        world.post("RECEIPT", world.line(1, item=laptop, target=world.a, unit_id=uuid.uuid4()))


def test_two_units_never_share_a_serial_number(world, laptop):
    first = world.post("RECEIPT", world.line(1, item=laptop, target=world.a, serial_no="SN-1")).transaction
    assert unit_of(first).serial_no == "SN-1"
    counts = world.counts()
    with pytest.raises(ConflictError) as error:
        world.post("RECEIPT", world.line(1, item=laptop, target=world.a, serial_no="SN-1"))
    assert error.value.code == "duplicate_serial" and world.counts() == counts


def test_a_lot_item_needs_its_own_lot(world):
    pen = world.new_item("Matador Pen", tracking_mode="LOT")
    other = world.new_item("Gel Pen", tracking_mode="LOT")
    refused(ValidationFailed, "lot_required", lambda: world.receive(5, item=pen))
    foreign = world.lot(other, "X")
    refused(ValidationFailed, "wrong_item",
            lambda: world.post("RECEIPT", world.line(5, item=pen, target=world.a, lot_id=foreign)))  # fmt: skip
    refused(ValidationFailed, "not_lot_tracked",
            lambda: world.post("RECEIPT", world.line(5, target=world.a, lot_id=foreign)))  # fmt: skip
    lot = world.lot(pen, "001")
    txn = world.post("RECEIPT", world.line(5, item=pen, target=world.a, lot_id=lot)).transaction
    assert InventoryLot.objects.get(pk=lot).received_txn_id == txn.pk
    refused(
        ValidationFailed,
        "not_lot_tracked",
        lambda: units.create_lot(world.actor, world.org, {"item": world.item.pk, "lot_no": "B"}),
    )


def test_lot_numbers_are_unique_per_item_and_dates_in_order(world):
    pen = world.new_item("Pen 2", tracking_mode="LOT")
    world.lot(pen, "001")
    with pytest.raises(ConflictError):
        world.lot(pen, "001")
    today = timezone.localdate()
    with pytest.raises(ValidationFailed):
        units.create_lot(world.actor, world.org, {
            "item": pen.pk, "lot_no": "2", "mfg_date": today, "expiry_date": today - timedelta(days=1),
        })  # fmt: skip


# ---------------------------------------------------------------- nesting
@pytest.fixture
def boxed(world, laptop):
    """A pallet with a box in it, and a laptop in the box, all at A."""
    pallet = receive_unit(world, world.new_item("Pallet", tracking_mode="SERIALIZED"))
    box = receive_unit(world, world.new_item("Box", tracking_mode="SERIALIZED"))
    device = receive_unit(world, laptop)
    units.attach(world.actor, box, pallet.pk)
    units.attach(world.actor, device, box.pk)
    return pallet, box, device


def places(*rows):
    return [InventoryUnit.objects.get(pk=x.pk).current_location_id for x in rows]


def test_issuing_a_parent_issues_everything_inside_it(world, boxed):
    pallet = boxed[0]
    txn = issue_unit(world, pallet).transaction
    assert txn.lines.count() == 3 and txn.lines.filter(cascaded=True).count() == 2
    assert places(*boxed) == [None, None, None]
    assert not any(in_stock(world, x) for x in boxed)
    assert {x.custodian_party_id for x in InventoryUnit.objects.for_org(world.org)} == {world.receiver.pk}
    assert selectors.ledger_mismatches() == []


def test_moving_a_parent_moves_its_children_and_reversal_brings_them_back(world, boxed):
    pallet = boxed[0]
    move = world.post(
        "TRANSFER_DISPATCH", world.line(1, item=pallet.item, source=world.a, target=world.b, unit_id=pallet.pk)
    ).transaction
    assert places(*boxed) == [world.b.pk] * 3
    reverse_transaction(move, world.actor, "wrong shelf")
    assert places(*boxed) == [world.a.pk] * 3
    assert selectors.ledger_mismatches() == []


def test_a_unit_inside_another_moves_only_with_it_until_detached(world, boxed):
    pallet, box, device = boxed
    refused(UnprocessableError, "unit_has_parent", lambda: issue_unit(world, device))
    units.detach(world.actor, device)
    issue_unit(world, device)
    assert places(pallet, box, device) == [world.a.pk, world.a.pk, None]
    with pytest.raises(ConflictError):
        units.detach(world.actor, device)


def test_reversing_a_receipt_is_refused_while_something_is_inside_the_unit(world, laptop):
    received = world.receive(1, item=world.new_item("Case", tracking_mode="SERIALIZED")).transaction
    case = unit_of(received)
    units.attach(world.actor, receive_unit(world, laptop), case.pk)
    refused(UnprocessableError, "unit_has_children", lambda: reverse_transaction(received, world.actor, "oops"))


def test_cycles_and_second_parents_are_refused(world, boxed):
    pallet, _box, device = boxed
    for child, parent in ((pallet, device), (pallet, pallet)):
        refused(ValidationFailed, "cycle", lambda c=child, p=parent: units.attach(world.actor, c, p.pk))
    with pytest.raises(ConflictError) as error:
        units.attach(world.actor, device, pallet.pk)
    assert error.value.code == "has_parent"


def test_units_in_different_places_cannot_be_nested(world, laptop):
    here, there = receive_unit(world, laptop), receive_unit(world, laptop, to=world.b)
    with pytest.raises(ConflictError) as error:
        units.attach(world.actor, here, there.pk)
    assert error.value.code == "not_same_place"


# ---------------------------------------------------------------- hardware fields
def test_posting_never_writes_what_hardware_detected(world, laptop):
    unit = receive_unit(world, laptop)
    seen = timezone.now() - timedelta(days=3)
    InventoryUnit.objects.filter(pk=unit.pk).update(
        last_detected_location=world.b, last_detected_at=seen, last_detection_source="GATE-1",
        detection_confidence="88.50",
    )  # fmt: skip
    fields = ("last_detected_location_id", "last_detected_at", "last_detection_source", "detection_confidence")
    before = InventoryUnit.objects.values_list(*fields).get(pk=unit.pk)
    issue = issue_unit(world, unit).transaction
    assert InventoryUnit.objects.values_list(*fields).get(pk=unit.pk) == before
    reverse_transaction(issue, world.actor, "not collected")
    assert InventoryUnit.objects.values_list(*fields).get(pk=unit.pk) == before
    assert places(unit) == [world.a.pk]


# ---------------------------------------------------------------- idempotency and refusals
def test_the_same_key_creates_the_units_once(world, laptop):
    key = str(uuid.uuid4())
    line = world.line(1, item=laptop, target=world.a, serial_no="S-9")
    first = world.post("RECEIPT", line, key=key)
    again = world.post("RECEIPT", line, key=key)
    assert again.replayed and again.transaction.pk == first.transaction.pk
    assert InventoryUnit.objects.for_org(world.org).count() == 1
    with pytest.raises(ConflictError):
        world.post("RECEIPT", world.line(1, item=laptop, target=world.a, serial_no="S-10"), key=key)


def test_replaying_an_issue_of_a_parent_writes_nothing(world, boxed):
    key = str(uuid.uuid4())
    line = world.line(1, item=boxed[0].item, source=world.a, unit_id=boxed[0].pk)
    world.post("ISSUE", line, key=key)
    before = world.counts()
    assert world.post("ISSUE", line, key=key).replayed and world.counts() == before


def test_issuing_a_unit_that_is_not_there_writes_nothing(world, laptop):
    unit = receive_unit(world, laptop)
    counts = world.counts()
    refused(UnprocessableError, "insufficient_stock",
            lambda: issue_unit(world, unit, frm=world.b))  # fmt: skip
    assert world.counts() == counts and places(unit) == [world.a.pk]


def test_a_refused_receipt_takes_no_oid(world, laptop):
    with pytest.raises(ValidationFailed):
        world.post("RECEIPT", world.line(1, item=laptop, target=world.a), world.line(2, item=laptop, target=world.a))
    assert receive_unit(world, laptop).oid.endswith("-000001")


# ---------------------------------------------------------------- identifiers
def register(world, target, value, technology="BARCODE", kind="ITEM", **extra):
    data = {"target_type": kind, "target_id": target, "technology": technology, "value": value, **extra}
    return identifiers.register(world.actor, world.org, data)


def test_every_location_has_an_internal_barcode(world):
    rows = InventoryIdentifier.objects.for_org(world.org).filter(target_type="LOCATION", is_internal=True)
    have = {x.target_id for x in rows}
    assert {world.a.pk, world.b.pk} <= have and len(have) == world.warehouse.locations.count()


def test_an_active_identifier_is_unique_and_free_again_after_deactivation(world):
    first = register(world, world.item.pk, "8901234567890", is_primary=True)
    with pytest.raises(ConflictError) as error:
        register(world, world.other.pk, "8901234567890")
    assert error.value.code == "duplicate_identifier"
    register(world, world.other.pk, "8901234567890", technology="RFID")  # per technology
    identifiers.deactivate(world.actor, first)
    assert register(world, world.other.pk, "8901234567890").is_active


def test_internal_codes_cannot_be_typed_in_or_switched_off(world, laptop):
    unit = receive_unit(world, laptop)
    own = InventoryIdentifier.objects.get(organization=world.org, target_id=unit.pk)
    with pytest.raises(ConflictError):
        identifiers.deactivate(world.actor, own)
    for value in ("INV-2026-000999", "LOC-0123456789AB", "  "):
        with pytest.raises(ValidationFailed):
            register(world, world.item.pk, value)


def test_another_organizations_target_is_not_found(world, two_orgs):
    with pytest.raises(NotFoundError):
        identifiers.register(two_orgs.b.user, two_orgs.b.organization, {
            "target_type": "ITEM", "target_id": world.item.pk, "technology": "QR", "value": "x",
        })  # fmt: skip
