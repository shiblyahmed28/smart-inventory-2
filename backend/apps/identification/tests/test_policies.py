"""Identification policies (7.3): precedence, and REQUIRED enforced by the posting service."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from apps.identification.services import policies, sessions
from apps.inventory import selectors as inventory_selectors
from apps.inventory.services import identifiers, transfers
from apps.inventory.services.documents import drafts, stock_in, stock_out
from apps.inventory.tests.world import build_world
from apps.warehouses import services as wh
from core.common.exceptions import UnprocessableError
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

URL, PERMISSION = "/api/v1/identification-policies/", "identification.policy.manage"


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


def say(world, value: str, level: str = "ORGANIZATION", target: Any = None, technology: str = "BARCODE") -> None:
    policies.set_policy(world.actor, world.org, technology, level, target, value)


def current(world, technology: str = "BARCODE") -> str:
    return policies.Resolver(world.org).value(
        technology, warehouse_id=world.warehouse.pk, item_type_id=world.kind.pk, item_id=world.item.pk
    )


def test_the_most_specific_level_wins(world):
    assert current(world) == "OPTIONAL"
    for value, level, target in (
        ("REQUIRED", "ORGANIZATION", None),
        ("DISABLED", "WAREHOUSE", world.warehouse.pk),
        ("REQUIRED", "ITEM_TYPE", world.kind.pk),
        ("DISABLED", "ITEM", world.item.pk),
    ):
        say(world, value, level, target)
        assert current(world) == value, level
    assert current(world, "QR") == "OPTIONAL"  # each technology on its own
    for row in policies.IdentificationPolicy.objects.for_org(world.org).filter(level="ITEM"):
        policies.remove(world.actor, row)
    assert current(world) == "REQUIRED"  # back to the item type


def receipt(world, **line: Any):
    document = stock_in.create(
        world.actor,
        world.org,
        world.warehouse.pk,
        {},
        [drafts.DocumentLine(item_id=world.item.pk, qty=Decimal(1), **line)],
    )
    return stock_in.post(world.actor, world.org, document.pk, "1", f"k-{document.pk}")


@pytest.mark.parametrize(
    "line",
    [
        {},  # typed by hand
        {"identification_method": "SCAN"},  # claims a scan, gives no code
        {"identification_method": "SCAN", "scanned_values": ("made-up",)},
        {"identification_method": "MANUAL", "scanned_values": ("SKU",)},
    ],
)
def test_a_required_line_without_a_code_that_names_it_is_refused(world, line):
    say(world, "REQUIRED")
    if line.get("scanned_values") == ("SKU",):
        line = line | {"scanned_values": (world.item.code,)}
    with pytest.raises(UnprocessableError) as raised:
        receipt(world, **line)
    assert raised.value.code == "identification_required" and raised.value.details[0]["field"] == "lines[0]"
    assert world.on_hand() == 0 and inventory_selectors.ledger_mismatches() == []


def test_a_scanned_line_passes_and_qr_has_to_be_a_qr(world):
    say(world, "REQUIRED")
    receipt(world, identification_method="SCAN", scanned_values=(world.item.code,))
    say(world, "OPTIONAL")
    say(world, "REQUIRED", technology="QR")
    with pytest.raises(UnprocessableError):
        receipt(world, identification_method="CAMERA", scanned_values=(world.item.code,))
    receipt(world, identification_method="CAMERA", scanned_values=(f"SI:ITEM:{world.item.code}",))
    assert world.on_hand(world.warehouse.locations.get(system_type="RECEIVING")) == 2


def test_the_api_refuses_a_manual_line_and_what_the_system_moves_is_not_asked(two_orgs, world):
    world.receive(5)
    say(world, "REQUIRED", "ITEM", world.item.pk)
    client = two_orgs.a.client
    body: dict[str, Any] = {"warehouse": str(world.warehouse.pk), "counterparty": str(world.receiver.pk)}
    body["lines"] = [{"item": str(world.item.pk), "qty": "1", "location": str(world.a.pk)}]
    made = client.post("/api/v1/stock-out/", body, format="json", headers={"Idempotency-Key": _key()})
    url = f"/api/v1/stock-out/{made.json()['id']}/post/"
    refused = client.post(url, {}, format="json", headers={"Idempotency-Key": _key(), "If-Match": '"1"'})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "identification_required"
    assert world.on_hand() == 5
    world.issue(1)  # posted by a service, not entered on a form: not asked
    assert world.on_hand() == 4


def _key() -> str:
    import uuid

    return str(uuid.uuid4())


def test_the_api_manages_policies_organization_wide(two_orgs, world):
    client = two_orgs.a.client
    body = {"technology": "BARCODE", "level": "ITEM", "target_id": str(world.item.pk), "value": "REQUIRED"}
    first = client.post(URL, body, format="json")
    assert first.status_code == 200 and first.json()["target_label"] == world.item.code
    again = client.post(URL, body | {"value": "DISABLED"}, format="json")
    assert again.json()["id"] == first.json()["id"] and client.get(URL).json()["count"] == 1
    assert client.post(URL, body | {"target_id": None}, format="json").status_code == 400
    assert client.post(URL, body | {"technology": "RFID"}, format="json").status_code == 400
    assert client.post(URL, body | {"level": "WAREHOUSE"}, format="json").status_code == 404  # not a warehouse
    other = two_orgs.b.client
    assert other.post(URL, body, format="json").status_code == 404
    assert other.delete(f"{URL}{first.json()['id']}/").status_code == 404
    assert other.get(URL).json()["count"] == 0
    nobody = two_orgs.new_user()
    grant(nobody, world.org, ["inventory.stock.view"], "ORGANIZATION")
    assert client_for(nobody, world.org).get(URL).status_code == 403
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-Z", "name_en": "Far"})
    narrow = two_orgs.new_user()
    grant(narrow, world.org, [PERMISSION], "WAREHOUSES", default_warehouses=[far.pk])
    refused = client_for(narrow, world.org).post(URL, body, format="json")
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "scope_too_narrow"
    assert client.delete(f"{URL}{first.json()['id']}/").status_code == 204


def test_two_required_technologies_need_both(world):
    say(world, "REQUIRED")
    say(world, "REQUIRED", technology="QR")
    for one in ((world.item.code,), (f"SI:ITEM:{world.item.code}",)):
        with pytest.raises(UnprocessableError):
            receipt(world, identification_method="SCAN", scanned_values=one)
    assert world.on_hand(world.warehouse.locations.get(system_type="RECEIVING")) == 0
    receipt(world, identification_method="SCAN", scanned_values=(world.item.code, f"SI:ITEM:{world.item.code}"))


def test_an_identifier_of_another_technology_is_no_proof(world):
    identifiers.register(
        world.actor,
        world.org,
        {"target_type": "ITEM", "target_id": world.item.pk, "technology": "RFID", "value": "E2-TAG-1"},
    )
    say(world, "REQUIRED")
    with pytest.raises(UnprocessableError):
        receipt(world, identification_method="SCAN", scanned_values=("E2-TAG-1",))


def test_a_transfer_is_not_dispatched_without_the_scan(world):
    world.receive(5)
    say(world, "REQUIRED")
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Depot"})

    def sent(**entered: Any):
        line = transfers.TransferLine(world.item.pk, Decimal(1), world.a.pk, **entered)
        draft = transfers.create(world.actor, world.org, world.warehouse.pk, far.pk, {}, [line])
        transfers.dispatch(world.actor, world.org, draft.pk, _key())

    with pytest.raises(UnprocessableError) as raised:
        sent()
    assert raised.value.code == "identification_required" and world.on_hand() == 5
    sent(identification_method="SCAN", scanned_values=(world.item.code,))
    assert world.on_hand() == 4


def test_a_unit_is_proven_by_its_own_code_not_the_items(world):
    router = world.new_item("ONU-1", tracking_mode="SERIALIZED")
    made = world.post("RECEIPT", world.line(1, item=router, target=world.a))
    unit = inventory_selectors.units(world.org).get(pk=made.transaction.lines.get().unit_id)
    say(world, "REQUIRED")

    def issue(code: str):
        line = drafts.DocumentLine(
            item_id=router.pk, qty=Decimal(1), unit_id=unit.pk, location_id=world.a.pk,
            identification_method="SCAN", scanned_values=(code,),
        )  # fmt: skip
        header = {"counterparty_id": world.receiver.pk}
        document = stock_out.create(world.actor, world.org, world.warehouse.pk, header, [line])
        stock_out.post(world.actor, world.org, document.pk, "1", _key())

    with pytest.raises(UnprocessableError):
        issue(router.code)
    issue(unit.oid)


def test_a_scanned_serial_proves_its_unit_in_and_out(world):
    router = world.new_item("ONU-1", tracking_mode="SERIALIZED")
    say(world, "REQUIRED")
    one = sessions.start(world.actor, world.org, "IN", world.warehouse.pk, {})
    fields = {"item_id": router.pk, "location_id": world.a.pk, "serial_no": "SN-1", "unit_cost": Decimal(5)}
    sessions.add_rows(world.actor, world.org, one.pk, fields=fields, value="SN-1", method="SCAN")
    sessions.post(world.actor, world.org, "IN", one.pk, _key())
    out = sessions.start(world.actor, world.org, "OUT", world.warehouse.pk, {"counterparty_id": world.receiver.pk})
    row, _ = sessions.scan_out(world.actor, world.org, out.pk, "SN-1", "SCAN")
    assert row.result == "VALID"
    sessions.post(world.actor, world.org, "OUT", out.pk, _key())
    assert inventory_selectors.units(world.org).get(serial_no="SN-1").current_location is None


def test_a_serial_proves_no_qr_code(world):
    router = world.new_item("ONU-2", tracking_mode="SERIALIZED")
    say(world, "REQUIRED", technology="QR")
    line = drafts.DocumentLine(
        item_id=router.pk, qty=Decimal(1), location_id=world.a.pk, serial_no="SN-2", unit_cost=Decimal(5),
        identification_method="SCAN", scanned_values=("SN-2",),
    )  # fmt: skip
    document = stock_in.create(world.actor, world.org, world.warehouse.pk, {}, [line])
    with pytest.raises(UnprocessableError):
        stock_in.post(world.actor, world.org, document.pk, "1", _key())
