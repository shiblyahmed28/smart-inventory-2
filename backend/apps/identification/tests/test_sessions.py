"""Mass stock in and out (7.4)."""

from __future__ import annotations

import time
import uuid
from decimal import Decimal
from typing import Any

import pytest
from django.db import connections
from django.utils import timezone

from apps.identification import selectors
from apps.identification.services import sessions
from apps.inventory import selectors as inventory_selectors
from apps.inventory.services import reservations
from apps.inventory.services.posting import reverse_transaction
from apps.inventory.tests.world import build_world
from apps.warehouses import services as wh
from core.common.exceptions import InvalidState, UnprocessableError, ValidationFailed
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

OUT, IN = "/api/v1/mass-stock-out/", "/api/v1/mass-stock-in/"


@pytest.fixture
def world(two_orgs):
    return build_world(two_orgs.a.user, two_orgs.a.organization)


@pytest.fixture
def router(world):
    return world.new_item("ONU-1", tracking_mode="SERIALIZED")


def key() -> str:
    return str(uuid.uuid4())


def stock(world, item, count: int) -> list[Any]:
    """`count` units of `item` on shelf A."""
    result = world.post(
        "RECEIPT",
        *[world.line(1, item=item, target=world.a) for _ in range(count)],
    )
    ids = result.transaction.lines.values_list("unit_id", flat=True)
    return list(inventory_selectors.units(world.org).filter(pk__in=ids))


def in_stock(world, item) -> int:
    return inventory_selectors.units(world.org).filter(item_id=item.pk, current_location__isnull=False).count()


def out_session(world) -> Any:
    header = {"counterparty_id": world.receiver.pk}
    return sessions.start(world.actor, world.org, "OUT", world.warehouse.pk, header)


def scan(world, session, value: str):
    return sessions.scan_out(world.actor, world.org, session.pk, value, "SCAN")


def post(world, session, **kwargs: Any):
    return sessions.post(world.actor, world.org, session.direction, session.pk, key(), **kwargs)


def test_an_already_issued_unit_is_flagged_and_left_out(world, router):
    gone, here = stock(world, router, 2)
    first = out_session(world)
    scan(world, first, gone.oid)
    issued = post(world, first)
    second = out_session(world)
    row, _ = scan(world, second, gone.oid)
    assert (row.result, row.note) == ("ALREADY_ISSUED", issued.document_number)
    assert scan(world, second, here.oid)[0].result == "VALID"
    assert scan(world, second, "no-such-thing")[0].result == "NOT_FOUND"
    assert scan(world, second, here.oid)[1] is True  # twice scanned, once listed
    with pytest.raises(UnprocessableError) as raised:
        post(world, second)
    assert raised.value.code == "unresolved_scans" and in_stock(world, router) == 1
    done = post(world, second, exclude_invalid=True)
    assert done.state == "POSTED" and in_stock(world, router) == 0
    assert inventory_selectors.ledger_mismatches() == []
    with pytest.raises(InvalidState):
        scan(world, done, here.oid)


def test_a_unit_issued_while_the_session_is_open_stops_the_post_once(world, router):
    a, b = stock(world, router, 2)
    mine, other = out_session(world), out_session(world)
    for unit in (a, b):
        scan(world, mine, unit.oid)
    scan(world, other, a.oid)
    post(world, other)
    with pytest.raises(UnprocessableError) as raised:
        post(world, mine)
    assert raised.value.code == "scans_changed" and in_stock(world, router) == 1
    assert [x.result for x in selectors.session_lines(mine)] == ["ALREADY_ISSUED", "VALID"]
    post(world, mine, exclude_invalid=True)
    assert in_stock(world, router) == 0


def test_the_posted_issue_can_be_reversed(world, router):
    (unit,) = stock(world, router, 1)
    session = out_session(world)
    scan(world, session, unit.oid)
    done = post(world, session)
    posted = inventory_selectors.transactions(world.org, None, {"number": done.document_number}).get()
    reverse_transaction(posted, world.actor, "scanned by mistake")
    assert in_stock(world, router) == 1


def row_values(world, session) -> list[tuple[str, str, str, Any]]:
    rows = selectors.session_lines(session)
    first = rows[0]
    found = [sessions.effective(x, first) for x in rows]
    names = {world.a.pk: "A", world.b.pk: "B", None: ""}
    items = {world.item.pk: "cable", None: ""}
    return [(items.get(x["item_id"], "other"), names[x["location_id"]], x["lot_no"], x["unit_cost"]) for x in found]


def test_blank_rows_take_the_first_row_and_an_override_stays_on_its_row(world):
    session = sessions.start(world.actor, world.org, "IN", world.warehouse.pk, {})
    batch = world.new_item("TONER", tracking_mode="LOT")

    def add(**fields: Any):
        return sessions.add_rows(world.actor, world.org, session.pk, fields=fields)[0]

    add(item_id=world.item.pk, location_id=world.a.pk, unit_cost=Decimal(10))
    add()
    override = add(location_id=world.b.pk, unit_cost=Decimal(12))
    add()
    add(item_id=batch.pk, lot_no="L-9")
    assert row_values(world, session) == [
        ("cable", "A", "", 10),
        ("cable", "A", "", 10),
        ("cable", "B", "", 12),
        ("cable", "A", "", 10),  # not the row above: the first
        ("other", "A", "L-9", None),  # another item takes no cost
    ]
    sessions.change_row(world.actor, world.org, session.pk, override.pk, {"location_id": None, "unit_cost": None})
    assert row_values(world, session)[2] == ("cable", "A", "", 10)
    post(world, session)
    assert world.on_hand(world.a) == 4 and world.on_hand(world.a, item=batch) == 1
    assert inventory_selectors.ledger_mismatches() == []


def test_serials_are_scanned_or_generated_into_one_receipt(world, router):
    session = sessions.start(world.actor, world.org, "IN", world.warehouse.pk, {})

    def add(**kwargs: Any):
        return sessions.add_rows(world.actor, world.org, session.pk, **kwargs)

    add(value=router.code, method="SCAN", fields={"location_id": world.a.pk, "unit_cost": Decimal(5)})
    sessions.remove_row(world.actor, world.org, "IN", session.pk, selectors.session_lines(session)[0].pk)
    add(fields={"item_id": router.pk, "location_id": world.a.pk, "serial_no": "SN-1"})
    assert add(value="SN-2", method="SCAN")[0].serial_no == "SN-2"
    assert add(value="SN-2", method="SCAN")[1] is True
    add(count=3)
    post(world, session)
    units = inventory_selectors.units(world.org).filter(item_id=router.pk)
    assert sorted(x.serial_no for x in units) == ["", "", "", "SN-1", "SN-2"]
    assert in_stock(world, router) == 5 and len({x.oid for x in units}) == 5


def test_an_expired_session_takes_no_more(world):
    session = out_session(world)
    session.expires_at = timezone.now()
    session.save()
    with pytest.raises(InvalidState) as raised:
        scan(world, session, "x")
    assert raised.value.code == "session_expired"


@pytest.mark.slow
@pytest.mark.timing
def test_500_units_are_issued_in_under_three_seconds(world, router):
    units = stock(world, router, 500)
    session = out_session(world)
    for unit in units:
        scan(world, session, unit.oid)
    started = time.perf_counter()
    post(world, session)
    took = time.perf_counter() - started
    assert took < 3, f"{took:.2f}s"
    assert in_stock(world, router) == 0


@pytest.mark.django_db(transaction=True)
def test_two_sessions_cannot_both_issue_a_unit(world, router):
    from concurrent.futures import ThreadPoolExecutor

    (unit,) = stock(world, router, 1)
    both = [out_session(world), out_session(world)]
    for session in both:
        scan(world, session, unit.oid)

    def work(session) -> str:
        try:
            post(world, session)
            return "posted"
        except UnprocessableError as error:
            return error.code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(2) as pool:
        outcomes = sorted(pool.map(work, both))
    assert outcomes.count("posted") == 1 and in_stock(world, router) == 0
    assert inventory_selectors.ledger_mismatches() == []


def test_the_api_runs_a_session_and_replays_the_post(two_orgs, world, router):
    client = two_orgs.a.client
    (unit,) = stock(world, router, 1)
    body = {"warehouse": str(world.warehouse.pk), "counterparty": str(world.receiver.pk)}
    made = client.post(OUT, body, format="json", headers={"Idempotency-Key": key()})
    assert made.status_code == 201 and made.json()["number"].startswith("SCN-")
    url = f"{OUT}{made.json()['id']}/"
    answer = client.post(
        f"{url}scans/", {"value": unit.oid, "method": "SCAN"}, format="json", headers={"Idempotency-Key": key()}
    )
    assert answer.json()["session"]["lines"][0]["oid"] == unit.oid
    assert client.post(f"{url}scans/", {}, format="json", headers={"Idempotency-Key": key()}).status_code == 400
    assert client.get(url).status_code == 200 and client.get(OUT).json()["count"] == 1
    once = {"Idempotency-Key": key()}
    first = client.post(f"{url}post/", {}, format="json", headers=once)
    again = client.post(f"{url}post/", {}, format="json", headers=once)
    assert first.status_code == again.status_code == 200 and first.json() == again.json()
    assert client.post(f"{url}post/", {"exclude_invalid": True}, format="json", headers=once).status_code == 409
    assert in_stock(world, router) == 0


def test_a_session_is_its_owners_and_scoped(two_orgs, world):
    client = two_orgs.a.client
    made = client.post(
        OUT, {"warehouse": str(world.warehouse.pk)}, format="json", headers={"Idempotency-Key": key()}
    ).json()
    url = f"{OUT}{made['id']}/"
    assert two_orgs.b.client.get(url).status_code == 404
    assert (
        two_orgs.b.client.post(
            OUT, {"warehouse": str(world.warehouse.pk)}, format="json", headers={"Idempotency-Key": key()}
        ).status_code
        == 404
    )
    colleague = two_orgs.new_user()
    codes = ["inventory.mass_stock_out.post", "inventory.stock_out.post", "inventory.stock.view"]
    grant(colleague, world.org, codes, "ORGANIZATION")
    assert client_for(colleague, world.org).get(url).status_code == 404  # not theirs
    nobody = two_orgs.new_user()
    grant(nobody, world.org, ["inventory.stock.view"], "ORGANIZATION")
    assert client_for(nobody, world.org).post(OUT, {}, format="json").status_code == 403
    assert (
        client.post(IN, {"warehouse": str(uuid.uuid4())}, format="json", headers={"Idempotency-Key": key()}).status_code
        == 404
    )
    assert client.delete(url, headers={"Idempotency-Key": key()}).status_code == 204
    assert (
        client.post(f"{url}scans/", {"value": "x"}, format="json", headers={"Idempotency-Key": key()}).status_code
        == 409
    )


def test_an_expired_session_leaves_the_list_and_can_be_thrown_away(two_orgs, world):
    session = out_session(world)
    session.expires_at = timezone.now()
    session.save()
    assert two_orgs.a.client.get(f"{OUT}?state=OPEN").json()["count"] == 0
    assert two_orgs.a.client.delete(f"{OUT}{session.pk}/", headers={"Idempotency-Key": key()}).status_code == 204


def test_every_change_needs_a_key_and_a_retry_adds_nothing(two_orgs, world, router):
    client = two_orgs.a.client
    body = {"warehouse": str(world.warehouse.pk)}
    assert client.post(IN, body, format="json").status_code == 400
    made = client.post(IN, body, format="json", headers={"Idempotency-Key": key()})
    url = f"{IN}{made.json()['id']}/"
    rows = {"item": str(router.pk), "count": 3}
    once = {"Idempotency-Key": key()}
    first = client.post(f"{url}scans/", rows, format="json", headers=once)
    again = client.post(f"{url}scans/", rows, format="json", headers=once)
    assert first.status_code == again.status_code == 200
    assert len(client.get(url).json()["lines"]) == 3
    assert client.post(f"{url}scans/", rows | {"count": 4}, format="json", headers=once).status_code == 409


def test_a_row_that_could_never_post_is_not_saved(world, router):
    session = sessions.start(world.actor, world.org, "IN", world.warehouse.pk, {})
    fields = {"item_id": router.pk, "serial_no": "A-1"}
    _, _ = sessions.add_rows(world.actor, world.org, session.pk, fields=fields)
    two, _ = sessions.add_rows(world.actor, world.org, session.pk, fields=fields | {"serial_no": "A-2"})
    for bad in ({"qty": Decimal(2)}, {"serial_no": "A-1"}):
        with pytest.raises(ValidationFailed):
            sessions.change_row(world.actor, world.org, session.pk, two.pk, bad)


def test_a_reserved_unit_is_not_shown_as_valid(world, router):
    (unit,) = stock(world, router, 1)
    hold = reservations.Hold(world.a.pk, router.pk, Decimal(1), unit_id=unit.pk)
    reservations.reserve(world.actor, world.org, [hold])
    row, _ = scan(world, out_session(world), unit.oid)
    assert (row.result, row.reason) == ("OUT_OF_SCOPE", "reserved")


def test_mass_stock_in_over_the_api_within_the_scope(two_orgs, world):
    client = two_orgs.a.client
    far = wh.create_warehouse(world.actor, world.org, {"code": "WH-Z", "name_en": "Far"})
    narrow = two_orgs.new_user()
    codes = ["inventory.mass_stock_in.post", "inventory.stock_in.post", "inventory.stock.view"]
    grant(narrow, world.org, codes, "WAREHOUSES", default_warehouses=[far.pk])
    body = {"warehouse": str(world.warehouse.pk)}
    headers = {"Idempotency-Key": key()}
    assert client_for(narrow, world.org).post(IN, body, format="json", headers=headers).status_code == 404
    url = f"{IN}{client.post(IN, body, format='json', headers={'Idempotency-Key': key()}).json()['id']}/"
    assert client_for(narrow, world.org).get(url).status_code == 404

    def send(method: str, rest: str, data: Any):
        return getattr(client, method)(url + rest, data, format="json", headers={"Idempotency-Key": key()})

    assert send("post", "scans/", {"count": 0}).status_code == 400
    row = {"item": str(world.item.pk), "location": str(world.a.pk), "qty": "2"}
    line = send("post", "scans/", row).json()["line"]
    assert send("patch", f"lines/{line}/", {"qty": "-1"}).status_code == 400
    assert send("patch", f"lines/{line}/", {"qty": "3"}).status_code == 200
    assert send("post", "post/", {"exclude_invalid": "perhaps"}).status_code == 400
    assert send("post", "post/", {}).json()["state"] == "POSTED" and world.on_hand() == 3
