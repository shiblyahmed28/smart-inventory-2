"""Month-end snapshots (8.6): the figures are the ledger's, they never change, and each reader gets their own."""

from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest
from django.core.management import call_command
from django.db import DatabaseError, transaction
from django.utils import timezone
from openpyxl import load_workbook

from apps.analytics.models import MonthlySnapshot, SnapshotLine, SnapshotPlace
from apps.analytics.services import snapshots, statements
from apps.inventory.tests.world import build_world
from apps.warehouses import services as wh
from core.common.exceptions import ConflictError, ValidationFailed
from core.files import selectors as files
from core.notifications.adapters.email import MockEmailAdapter
from core.notifications.services import ensure_default_rules
from core.organizations.tests.fixtures import client_for, grant
from core.settings_registry import services as settings_services

pytestmark = pytest.mark.django_db

CODES = ["analytics.snapshot.view", "inventory.stock.view", "inventory.stock.view_value"]


@dataclass
class Month:
    world: Any
    a: Any
    b: Any
    places: dict[str, Any]
    two_orgs: Any

    def reader(self, codes: list[str], warehouses: list[Any], role: str) -> Any:
        user = self.two_orgs.new_user()
        grant(user, self.world.org, codes, "WAREHOUSES", code=role, default_warehouses=[w.pk for w in warehouses])
        return user

    def client(self, user: Any) -> Any:
        return client_for(user, self.world.org)


def on(monkeypatch: Any, day: date, hour: int = 12) -> None:
    moment = datetime(day.year, day.month, day.day, hour, tzinfo=timezone.get_current_timezone())
    monkeypatch.setattr(timezone, "now", lambda: moment)


@pytest.fixture
def months(two_orgs, monkeypatch) -> Month:
    """August: 100 Paper into WH-A at 2.00 and 40 into WH-B. September: 50 more into WH-A at 3.00, 30 issued from it,
    5 of it found damaged. Today is 1 October."""
    on(monkeypatch, date(2026, 8, 10))
    world = build_world(two_orgs.a.user, two_orgs.a.organization)
    b = wh.create_warehouse(world.actor, world.org, {"code": "WH-B", "name_en": "Depot"})
    shelf = wh.create_location(world.actor, b, {"code": "S"})
    world.post("RECEIPT", world.line(100, target=world.a, unit_cost=Decimal(2)))
    world.post("RECEIPT", world.line(40, target=shelf, unit_cost=Decimal(2)), warehouse_id=b.pk)
    on(monkeypatch, date(2026, 9, 15))
    world.post("RECEIPT", world.line(50, target=world.a, unit_cost=Decimal(3)))
    world.issue(30)
    world.post(
        "STATUS_CHANGE", world.line(5, source=world.a, target=world.a, to_status="DAMAGED"), reason_code="DAMAGE"
    )
    on(monkeypatch, date(2026, 10, 1))
    return Month(world, world.warehouse, b, {"b": shelf}, two_orgs)


def figures(snapshot: MonthlySnapshot, warehouse: Any) -> dict[str, Decimal]:
    line = SnapshotLine.objects.get(snapshot=snapshot, warehouse=warehouse)
    return {name: getattr(line, name) for name in (*statements.QUANTITIES, *statements.VALUES)}


def test_closing_of_a_month_is_the_opening_of_the_next(months, monkeypatch):
    org = months.world.org
    august = snapshots.take(org, date(2026, 8, 1))
    september = snapshots.take(org, date(2026, 9, 1))
    for warehouse in (months.a, months.b):
        closed, opened = figures(august, warehouse), figures(september, warehouse)
        assert closed["closing_qty"] == opened["opening_qty"] and closed["closing_value"] == opened["opening_value"]


def test_the_figures_are_the_ledgers(months):
    org = months.world.org
    september = snapshots.take(org, date(2026, 9, 1))
    at_a = figures(september, months.a)
    # 100 + 50 - 30; what only changed status is neither in nor out. The demo organization averages over all its
    # warehouses: (280 for both of August + 150) / 190
    assert (at_a["opening_qty"], at_a["in_qty"], at_a["out_qty"], at_a["closing_qty"]) == (100, 50, 30, 120)
    assert (at_a["opening_value"], at_a["in_value"]) == (200, 150)
    average = Decimal(430) / 190
    assert abs(at_a["closing_value"] - 120 * average) < Decimal("0.001")
    assert abs(at_a["out_value"] - 30 * average) < Decimal("0.001")
    total = at_a["opening_value"] + at_a["in_value"] - at_a["out_value"] + at_a["revaluation_value"]
    assert total == at_a["closing_value"]
    line = SnapshotLine.objects.get(snapshot=september, warehouse=months.a)
    places = {p.location.full_code: p.qty for p in SnapshotPlace.objects.filter(line=line).select_related("location")}
    assert places == {months.world.a.full_code: 120}
    assert line.reserved_qty == 0  # taken on time: the reservations of month end
    late = snapshots.take(org, date(2026, 8, 1))
    assert SnapshotLine.objects.filter(snapshot=late, reserved_qty__isnull=False).count() == 0


def test_a_snapshot_is_taken_once_and_only_of_a_finished_month(months):
    org = months.world.org
    snapshots.take(org, date(2026, 9, 1))
    with pytest.raises(ConflictError):
        snapshots.take(org, date(2026, 9, 20))
    with pytest.raises(ValidationFailed):
        snapshots.take(org, date(2026, 10, 1))


@pytest.mark.parametrize("model", [MonthlySnapshot, SnapshotLine, SnapshotPlace])
def test_the_database_refuses_to_change_a_snapshot(months, model):
    snapshots.take(months.world.org, date(2026, 9, 1))
    row = model.objects.first()
    with pytest.raises(DatabaseError, match="immutable"), transaction.atomic():
        model.objects.filter(pk=row.pk).update(updated_at=timezone.now())
    with (
        pytest.raises(DatabaseError, match="immutable"),
        transaction.atomic(),
        transaction.get_connection().cursor() as cursor,
    ):
        cursor.execute(f"DELETE FROM {model._meta.db_table} WHERE id = %s", [row.pk])


def test_backfill_takes_the_missing_months_and_leaves_the_others(months):
    org = months.world.org
    snapshots.take(org, date(2026, 9, 1))
    out = io.StringIO()
    call_command("backfill_snapshots", "--from", "2026-08", "--org", org.code, stdout=out)
    assert "2026-08: taken" in out.getvalue() and "2026-09: already there" in out.getvalue()


def test_the_nightly_run_takes_last_month_once_from_the_set_day(months, monkeypatch):
    assert len(snapshots.run_due(date(2026, 10, 1))) >= 1
    assert snapshots.run_due(date(2026, 10, 1)) == []
    assert snapshots.run_due(date(2026, 10, 2)) == []


def sheet_text(content: bytes) -> str:
    sheet = load_workbook(io.BytesIO(content), read_only=True)["Report"]
    return "\n".join(str(v) for row in sheet.iter_rows(values_only=True) for v in row if v is not None)


def test_every_recipient_gets_only_their_own_warehouses(months, django_capture_on_commit_callbacks):
    org = months.world.org
    ensure_default_rules(org)
    only_a = months.reader(CODES, [months.a], "STORE_INCHARGE")
    both = months.reader(CODES, [months.a, months.b], "MANAGEMENT")
    MockEmailAdapter.clear()
    with django_capture_on_commit_callbacks(execute=True):
        snapshots.run_due(date(2026, 10, 1))
    sent = {x.message.to: x.message for x in MockEmailAdapter.outbox}
    assert only_a.email in sent and both.email in sent
    mine = {name: content for name, _, content in sent[only_a.email].attachments}
    assert sorted(mine) == ["stock-statement-2026-09.pdf", "stock-statement-2026-09.xlsx"]
    assert mine["stock-statement-2026-09.pdf"].startswith(b"%PDF")
    text = sheet_text(mine["stock-statement-2026-09.xlsx"])
    assert "WH-A" in text and "WH-B" not in text and "Consolidated" in text
    theirs = {name: content for name, _, content in sent[both.email].attachments}
    assert "WH-B" in sheet_text(theirs["stock-statement-2026-09.xlsx"])


def test_someone_who_sees_no_stock_is_not_written_to(months, django_capture_on_commit_callbacks):
    ensure_default_rules(months.world.org)
    blind = months.reader(["analytics.snapshot.view"], [months.a], "STORE_INCHARGE")
    MockEmailAdapter.clear()
    with django_capture_on_commit_callbacks(execute=True):
        snapshots.run_due(date(2026, 10, 1))
    assert blind.email not in {x.message.to for x in MockEmailAdapter.outbox}


def test_the_same_reach_shares_one_file(months, monkeypatch):
    snapshot = snapshots.take(months.world.org, date(2026, 9, 1))
    one, two = (months.reader(CODES, [months.a], code) for code in ("STORE_INCHARGE", "SUPERVISOR"))
    payload = {"snapshot_id": str(snapshot.pk), "organization_id": str(months.world.org.pk)}
    first = statements.attachments(payload, one, "en") or []
    second = statements.attachments(payload, two, "en") or []
    assert [x.key for x in first] == [x.key for x in second]
    assert first
    assert files.storage().open(first[0].key).read(4) == b"%PDF"
    bangla = statements.attachments(payload, one, "bn")
    assert bangla is not None and [x.key for x in bangla] != [x.key for x in first]


def test_the_api_lists_shows_and_downloads_within_the_scope(months):
    snapshot = snapshots.take(months.world.org, date(2026, 9, 1))
    reader = months.reader(CODES, [months.a], "STORE_INCHARGE")
    client = months.client(reader)
    listed = client.get("/api/v1/snapshots/").json()
    assert [(x["period_start"], x["closing_value"]) for x in listed["results"]] == [("2026-09-01", "271.58")]
    url = f"/api/v1/snapshots/{snapshot.pk}/lines/"
    found = client.get(url).json()
    assert [(x["warehouse_code"], x["closing_qty"]) for x in found["results"]] == [("WH-A", "120")]
    assert client.get(f"{url}?warehouse={months.b.pk}").status_code == 404
    assert client.get(f"{url}?warehouse=nope").status_code == 400
    statement = f"/api/v1/snapshots/{snapshot.pk}/statement/"
    made = client.get(f"{statement}?file=xlsx&language=bn")
    assert made.status_code == 200 and "WH-B" not in sheet_text(made.content)
    assert client.get(statement).content.startswith(b"%PDF")
    assert client.get(f"{statement}?file=doc").status_code == 400
    assert client.get(f"/api/v1/snapshots/{uuid.uuid4()}/lines/").status_code == 404
    nobody = months.two_orgs.new_user()
    grant(nobody, months.world.org, ["inventory.stock.view"], code="STORE_KEEPER")
    assert months.client(nobody).get("/api/v1/snapshots/").status_code == 403
    assert months.client(nobody).get(statement).status_code == 403
    assert months.two_orgs.b.client.get(url).status_code == 404


def test_without_the_value_permission_there_is_no_money(months):
    snapshot = snapshots.take(months.world.org, date(2026, 9, 1))
    reader = months.reader(CODES[:2], [months.a], "STORE_KEEPER")
    client = months.client(reader)
    assert "closing_value" not in client.get("/api/v1/snapshots/").json()["results"][0]
    assert "closing_value" not in client.get(f"/api/v1/snapshots/{snapshot.pk}/lines/").json()["results"][0]
    text = sheet_text(client.get(f"/api/v1/snapshots/{snapshot.pk}/statement/?file=xlsx").content)
    assert "value" not in text.lower()


def test_nothing_is_taken_before_the_set_day(months):
    org = months.world.org
    settings_services.set_value(months.world.actor, snapshots.DAY_SETTING, 5, organization=org)

    def taken() -> bool:
        return MonthlySnapshot.objects.filter(organization=org).exists()

    snapshots.run_due(date(2026, 10, 4))
    assert not taken()
    snapshots.run_due(date(2026, 10, 5))
    assert taken()


def test_statement_files_are_kept_under_their_organization(months):
    snapshot = snapshots.take(months.world.org, date(2026, 9, 1))
    reader = months.reader(CODES, [months.a], "STORE_INCHARGE")
    payload = {"snapshot_id": str(snapshot.pk), "organization_id": str(months.world.org.pk)}
    made = statements.attachments(payload, reader, "en") or []
    assert made and all(x.key.startswith(f"{months.world.org.pk}/") for x in made)


def test_no_file_is_built_when_no_mail_will_leave(months, monkeypatch):
    snapshot = snapshots.take(months.world.org, date(2026, 9, 1))
    reader = months.reader(CODES, [months.a], "STORE_INCHARGE")
    payload = {"snapshot_id": str(snapshot.pk), "organization_id": str(months.world.org.pk)}
    monkeypatch.setattr(statements, "content", lambda *args: pytest.fail("a file was built"))
    assert statements.attachments(payload, reader, "en", send=False) == []
    blind = months.reader(["analytics.snapshot.view"], [months.a], "SUPERVISOR")
    assert statements.attachments(payload, blind, "en", send=False) is None
