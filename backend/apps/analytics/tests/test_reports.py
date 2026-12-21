"""The report engine (8.3): columns, formats, access, combined totals, background runs."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pypdf
import pytest
from django.core.cache import cache
from django.utils import timezone
from openpyxl import load_workbook

from apps.analytics.models import ReportExecution, ReportRoleAccess
from apps.analytics.reports import render
from apps.analytics.services import reports as engine
from apps.inventory.tests.world import build_world
from apps.masterdata import services as md
from apps.masterdata.models import UOM
from apps.warehouses import services as wh
from core.audit.models import AuditLog
from core.notifications.models import Notification
from core.notifications.services import ensure_default_rules
from core.organizations.tests.factories import make_member
from core.organizations.tests.fixtures import client_for, grant
from core.rbac.models import Role, RoleAssignment
from core.settings_registry import services as settings_services

pytestmark = pytest.mark.django_db

USE, MANAGE = "analytics.report.view", "analytics.report.manage"
EXPORT = "analytics.report.export"
STOCK, VALUE = "inventory.stock.view", "inventory.stock.view_value"
REPORT = "/api/v1/reports/stock_balance"
FORMATS = ("pdf", "xlsx", "csv")


@dataclass
class Site:
    world: Any
    two_orgs: Any
    b: Any
    c: Any

    def person(self, codes: list[str], role: str, warehouses: list[Any] | None = None) -> Any:
        user = self.two_orgs.new_user()
        extra: dict[str, Any] = {"code": role}
        if warehouses is not None:
            extra["default_warehouses"] = [w.pk for w in warehouses]
        if Role.objects.filter(organization=self.world.org, code=role).exists():
            make_member(user, self.world.org)
            give(user, self.world.org, Role.objects.get(organization=self.world.org, code=role))
        else:
            grant(user, self.world.org, codes, "ORGANIZATION" if warehouses is None else "WAREHOUSES", **extra)
        return user

    def client(self, user: Any) -> Any:
        return client_for(user, self.world.org)


def give(user: Any, organization: Any, role: Role) -> None:
    RoleAssignment.objects.create(organization=organization, user=user, role=role, scope_mode="INHERIT")


@pytest.fixture
def site(two_orgs) -> Site:
    """One item: 100 in WH-A, 200 in WH-B, 50 in WH-C, each at 2.00."""
    cache.clear()
    world = build_world(two_orgs.a.user, two_orgs.a.organization)
    places = {}
    for code, qty in (("WH-B", 200), ("WH-C", 50)):
        warehouse = wh.create_warehouse(world.actor, world.org, {"code": code, "name_en": code})
        place = wh.create_location(world.actor, warehouse, {"code": "S"})
        world.post("RECEIPT", world.line(qty, target=place, unit_cost=Decimal(2)), warehouse_id=warehouse.pk)
        places[code] = warehouse
    world.post("RECEIPT", world.line(100, target=world.a, unit_cost=Decimal(2)))
    return Site(world, two_orgs, places["WH-B"], places["WH-C"])


@pytest.fixture
def keeper(site) -> Any:
    """Supervisor of WH-A and WH-B who may see values."""
    return site.person([USE, EXPORT, STOCK, VALUE], "SUPERVISOR", [site.world.warehouse, site.b])


def export(site: Site, user: Any, fmt: str, **body: Any) -> Any:
    return site.client(user).post(f"{REPORT}/export/", {"format": fmt, **body}, format="json")


def text_of(fmt: str, content: bytes) -> str:
    """Everything a person could read in the file."""
    if fmt == "csv":
        return "\n".join(",".join(row) for row in csv.reader(io.StringIO(content.decode("utf-8-sig"))))
    if fmt == "xlsx":
        sheet = load_workbook(io.BytesIO(content), read_only=True)["Report"]
        return "\n".join(
            ",".join("" if v is None else str(v) for v in row) for row in sheet.iter_rows(values_only=True)
        )
    return "\n".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(content)).pages)


def test_a_column_that_was_not_chosen_is_in_none_of_the_four_formats(site, keeper):
    chosen = {"columns": ["sku", "on_hand"]}
    shown = site.client(keeper).post(f"{REPORT}/data/", chosen, format="json").json()
    assert shown["columns"] == ["sku", "on_hand"]
    assert {k for row in shown["results"] for k in row} == {"sku", "on_hand", "warehouse_id"}
    for fmt in FORMATS:
        response = export(site, keeper, fmt, **chosen)
        assert response.status_code == 200, response.content
        assert response["Content-Disposition"].endswith(f'.{fmt}"')
        text = text_of(fmt, response.content)
        assert "Item code" in text and "On hand" in text and "TST-" in text, (fmt, text)
        for absent in ("Reserved", "Available", "Value", "Paper", "Unit"):
            assert absent not in text, (fmt, absent)


def test_the_default_columns_and_their_order(site, keeper):
    shown = site.client(keeper).post(f"{REPORT}/data/", {}, format="json").json()
    assert shown["columns"] == [
        "warehouse", "sku", "item_name", "unit", "on_hand", "reserved", "unrestricted", "quality_inspection",
        "blocked", "returns", "in_transfer", "value",
    ]  # fmt: skip
    mixed = site.client(keeper).post(f"{REPORT}/data/", {"columns": ["on_hand", "sku"]}, format="json").json()
    assert mixed["columns"] == ["sku", "on_hand"]


@pytest.mark.parametrize("body", [{"columns": ["sku", "secret"]}, {"mode": "sideways"}, {"columns": "sku"}])
def test_a_bad_choice_is_refused(site, keeper, body):
    assert site.client(keeper).post(f"{REPORT}/data/", body, format="json").status_code == 400


def test_combined_adds_up_only_the_warehouses_in_scope(site, keeper):
    shown = site.client(keeper).post(f"{REPORT}/data/", {"mode": "combined"}, format="json").json()
    assert shown["count"] == 1 and "warehouse" not in shown["columns"]
    assert shown["results"][0]["on_hand"] == "300" and shown["totals"] == {"value": "600.00"}
    text = text_of("csv", export(site, keeper, "csv", mode="combined").content)
    assert "300" in text and "600.00" in text and "350" not in text and "WH-C" not in text


def test_separate_has_a_section_and_a_total_per_warehouse(site, keeper):
    text = text_of("csv", export(site, keeper, "csv").content)
    assert "WH-A · Store" in text and "WH-B · WH-B" in text and "WH-C" not in text
    assert "200.00" in text and "400.00" in text and "Grand total" in text and "600.00" in text


def test_a_warehouse_out_of_scope_is_not_found(site, keeper):
    asked = {"filters": {"warehouses": [str(site.c.pk)]}}
    assert site.client(keeper).post(f"{REPORT}/data/", asked, format="json").status_code == 404
    assert export(site, keeper, "csv", **asked).status_code == 404


def test_without_the_value_permission_money_is_neither_offered_nor_given(site):
    user = site.person([USE, EXPORT, STOCK], "SUPERVISOR", [site.world.warehouse])
    listed = {x["code"]: x for x in site.client(user).get("/api/v1/reports/").json()["results"]}
    assert "value" not in [c["key"] for c in listed["stock_balance"]["columns"]]
    assert "stock_valuation" not in listed  # a report of values needs the right to see them
    assert "value" not in site.client(user).post(f"{REPORT}/data/", {}, format="json").json()["columns"]
    assert export(site, user, "csv", columns=["value"]).status_code == 400


def test_a_role_without_excel_is_refused_excel(site):
    user = site.person([USE, EXPORT, STOCK], "STORE_KEEPER", [site.world.warehouse])
    listed = site.client(user).get("/api/v1/reports/").json()["results"]
    assert listed[0]["code"] == "stock_balance" and all(x["formats"] == [] for x in listed)
    assert site.client(user).post(f"{REPORT}/data/", {}, format="json").status_code == 200
    assert export(site, user, "xlsx").status_code == 403
    assert not ReportExecution.objects.exists()


def test_without_the_export_permission_no_file_whatever_the_role_says(site):
    user = site.person([USE, STOCK], "SUPERVISOR", [site.world.warehouse])
    assert all(x["formats"] == [] for x in site.client(user).get("/api/v1/reports/").json()["results"])
    assert export(site, user, "csv").status_code == 403


def test_a_role_without_the_report_sees_nothing_and_is_refused(site):
    user = site.person([USE, EXPORT, STOCK], "GATE_GUARD")
    assert site.client(user).get("/api/v1/reports/").json()["results"] == []
    assert site.client(user).post(f"{REPORT}/data/", {}, format="json").status_code == 403


def test_one_roles_reach_is_not_lent_to_another_roles_export(site):
    user = site.person([USE, EXPORT, STOCK], "STORE_KEEPER")  # looks everywhere
    grant(
        user,
        site.world.org,
        [USE, EXPORT],
        "WAREHOUSES",
        code="SUPERVISOR",
        default_warehouses=[site.world.warehouse.pk],
    )
    assert "WH-C" in text_of_data(site, user)
    text = text_of("csv", export(site, user, "csv").content)
    assert "WH-A" in text and "WH-B" not in text and "WH-C" not in text


def text_of_data(site: Site, user: Any) -> str:
    return str(site.client(user).post(f"{REPORT}/data/", {}, format="json").json()["results"])


def test_bangla_is_readable_in_the_pdf_and_the_workbook(site, keeper):
    md.update_item(site.world.actor, site.world.item, {"name_bn": "কাগজ"})
    pdf = text_of("pdf", export(site, keeper, "pdf", language="bn", columns=["sku", "item_name", "on_hand"]).content)
    # text is extracted glyph by glyph: spaces appear inside words and pre-base vowel signs come out of order
    assert "কাগজ" in pdf and "মজুত" in pdf.replace(" ", "") and "১০০" in pdf, pdf
    book = text_of("xlsx", export(site, keeper, "xlsx", language="bn").content)
    assert "কাগজ" in book and "মজুত স্থিতি" in book and "হাতে আছে" in book


def test_a_name_that_looks_like_a_formula_stays_text(site, keeper):
    md.update_item(site.world.actor, site.world.item, {"name_en": "=1+1"})
    assert "'=1+1" in export(site, keeper, "csv").content.decode("utf-8-sig")
    sheet = load_workbook(io.BytesIO(export(site, keeper, "xlsx").content))["Report"]
    found = [c for row in sheet.iter_rows() for c in row if c.value == "=1+1"]
    assert found and all(c.data_type == "s" for c in found)


def test_every_export_is_recorded_and_audited(site, keeper):
    export(site, keeper, "csv")
    execution = ReportExecution.objects.get()
    assert (execution.status, execution.row_count, execution.file) == ("DONE", 2, "")
    assert site.client(keeper).get(f"/api/v1/report-executions/{execution.pk}/").json()["kept"] is False
    assert AuditLog.objects.filter(action="analytics.report.exported", actor_id=keeper.pk).count() == 1


def make_large(site: Site) -> None:
    settings_services.set_value(site.world.actor, "analytics.report_async_rows", 1, organization=site.world.org)


def test_a_large_report_is_made_in_the_background_and_announced(site, keeper, django_capture_on_commit_callbacks):
    make_large(site)
    ensure_default_rules(site.world.org)
    with django_capture_on_commit_callbacks(execute=True):
        response = export(site, keeper, "xlsx")
    assert response.status_code == 202, response.content
    pk = response.json()["execution"]["id"]
    client = site.client(keeper)
    found = client.get(f"/api/v1/report-executions/{pk}/").json()
    assert (found["status"], found["row_count"], found["failure"]) == ("DONE", 2, "")
    assert [x["id"] for x in client.get("/api/v1/report-executions/").json()["results"]] == [pk]
    note = Notification.objects.get(user=keeper, event_type="analytics.report.ready")
    assert "Stock balance" in note.title
    link = client.post(f"/api/v1/report-executions/{pk}/download-url/").json()["url"]
    got = site.client(keeper).get(link)
    assert got.status_code == 200 and "WH-A" in text_of("xlsx", got.content)
    assert engine.run_queued(pk) == "DONE" and ReportExecution.objects.count() == 1  # delivered twice

    other = site.person([USE, EXPORT, STOCK], "SUPERVISOR")
    assert site.client(other).get(f"/api/v1/report-executions/{pk}/").status_code == 404
    assert site.client(other).post(f"/api/v1/report-executions/{pk}/download-url/").status_code == 404
    # the role loses the export: the link already issued stops working
    ReportRoleAccess.objects.create(
        organization=site.world.org,
        role=Role.objects.get(organization=site.world.org, code="SUPERVISOR"),
        report_code="stock_balance",
        can_view=True,
    )
    assert client.get(link).status_code == 404
    assert client.post(f"/api/v1/report-executions/{pk}/download-url/").status_code == 404
    assert client.get("/api/reports/download/nonsense/").status_code == 404


def test_a_queued_report_is_refused_when_the_warehouse_was_taken_away(site, keeper):
    make_large(site)
    pk = export(site, keeper, "csv").json()["execution"]["id"]  # not run: the commit callbacks are not executed
    ReportExecution.objects.filter(pk=pk).update(warehouse_ids=[str(site.c.pk)])
    assert engine.run_queued(pk) == "FAILED"
    assert ReportExecution.objects.get(pk=pk).failure == "not_allowed"


def test_a_pdf_of_many_pages_is_queued(site, keeper):
    settings_services.set_value(site.world.actor, "analytics.report_pdf_pages", 1, organization=site.world.org)
    assert engine.is_large(site.world.org, "pdf", 31) and not engine.is_large(site.world.org, "csv", 31)


def test_saved_reports_are_ones_own(site, keeper):
    client = site.client(keeper)
    body = {"report": "stock_balance", "name": "Mine", "columns": ["sku", "on_hand"], "mode": "combined"}
    made = client.post("/api/v1/saved-reports/", body, format="json")
    assert made.status_code == 201, made.content
    assert made.json()["params"] == {"columns": ["sku", "on_hand"], "mode": "combined", "filters": {}}
    assert client.post("/api/v1/saved-reports/", body, format="json").status_code == 400
    assert client.post("/api/v1/saved-reports/", {**body, "report": "no"}, format="json").status_code == 404
    assert client.post("/api/v1/saved-reports/", {**body, "name": ""}, format="json").status_code == 400
    pk = made.json()["id"]
    other = site.person([USE, EXPORT, STOCK], "SUPERVISOR")
    assert site.client(other).get("/api/v1/saved-reports/").json()["results"] == []
    assert site.client(other).delete(f"/api/v1/saved-reports/{pk}/").status_code == 404
    assert client.delete(f"/api/v1/saved-reports/{pk}/").status_code == 204


def test_an_admin_sets_what_a_role_may_do(site):
    admin = site.person([USE, MANAGE], "ADMIN")
    keeper_user = site.person([USE, EXPORT, STOCK], "STORE_KEEPER")
    role = Role.objects.get(organization=site.world.org, code="STORE_KEEPER")
    client = site.client(admin)
    rows = {x["role_code"]: x for x in client.get(f"{REPORT}/access/").json()["results"]}
    assert rows["STORE_KEEPER"]["actions"] == ["view"] and rows["STORE_KEEPER"]["is_default"]
    body = {"role": str(role.pk), "actions": ["view", "export_xlsx"]}
    assert client.patch(f"{REPORT}/access/", body, format="json").status_code == 204
    assert export(site, keeper_user, "xlsx").status_code == 200 and export(site, keeper_user, "pdf").status_code == 403
    assert AuditLog.objects.filter(action="analytics.report_access.changed").count() == 1

    assert client.patch(f"{REPORT}/access/", {**body, "actions": []}, format="json").status_code == 204
    assert site.client(keeper_user).post(f"{REPORT}/data/", {}, format="json").status_code == 403
    assert client.patch(f"{REPORT}/access/", {**body, "actions": ["export_csv"]}, format="json").status_code == 400
    assert client.patch(f"{REPORT}/access/", {**body, "actions": ["print"]}, format="json").status_code == 400
    assert client.get("/api/v1/reports/nothing/access/").status_code == 404
    assert client.patch(f"{REPORT}/access/", {**body, "role": str(site.c.pk)}, format="json").status_code == 404
    assert site.client(keeper_user).get(f"{REPORT}/access/").status_code == 403
    narrow = site.person([MANAGE], "NARROW", [site.world.warehouse])
    assert site.client(narrow).get(f"{REPORT}/access/").status_code == 403


def test_no_permission_unknown_report_and_another_organization(site, keeper):
    nobody = site.two_orgs.nobody(site.world.org)
    assert nobody.get("/api/v1/reports/").status_code == 403
    assert nobody.post(f"{REPORT}/data/", {}, format="json").status_code == 403
    assert site.client(keeper).post("/api/v1/reports/nothing/data/", {}, format="json").status_code == 404
    export(site, keeper, "csv")
    execution = ReportExecution.objects.get()
    other_org = site.two_orgs.b.organization
    stranger = site.two_orgs.new_user()
    grant(stranger, other_org, [USE, EXPORT, STOCK], code="SUPERVISOR")
    outsider = client_for(stranger, other_org)
    assert outsider.get(f"/api/v1/report-executions/{execution.pk}/").status_code == 404
    theirs = outsider.post(f"{REPORT}/data/", {"filters": {"warehouses": [str(site.b.pk)]}}, format="json")
    assert theirs.status_code == 404
    assert outsider.post(f"{REPORT}/data/", {}, format="json").json()["results"] == []


def test_a_long_list_of_warehouses_is_counted_in_the_header():
    codes = [f"W{n}" for n in range(13)]
    assert engine._listed(codes[:2], False) == "W0, W1" and engine._listed([], False) == "-"
    assert engine._listed(codes, False) == "13 warehouses" and engine._listed(codes, True) == "১৩টি গুদাম"


def test_the_writers_group_thousands_and_keep_money_places():
    assert render.plain(Decimal("1234567.5"), "money") == "1234567.50"
    assert render.plain(Decimal("5.000000"), "quantity") == "5"


def test_a_report_with_a_period_is_saved_with_only_the_dates_chosen(site, keeper):
    client = site.client(keeper)
    body = {"report": "movement_register", "name": "Latest"}
    made = client.post("/api/v1/saved-reports/", body, format="json")
    assert made.status_code == 201, made.content
    assert made.json()["params"]["filters"] == {}  # "the last 30 days" stays the last 30 days
    dated = {**body, "name": "December", "filters": {"date_from": "2026-12-01"}}
    made = client.post("/api/v1/saved-reports/", dated, format="json")
    assert made.status_code == 201, made.content
    assert made.json()["params"]["filters"] == {"date_from": "2026-12-01"}


def test_an_export_left_running_is_closed_as_failed(site, keeper):
    """A worker that dies leaves the execution RUNNING: nobody is told and it never ends."""
    execution = ReportExecution.objects.create(
        organization=site.world.org, user=keeper, report_code="stock_balance", format="csv", status="RUNNING"
    )
    fresh = ReportExecution.objects.create(
        organization=site.world.org, user=keeper, report_code="stock_balance", format="csv", status="RUNNING"
    )
    ReportExecution.objects.filter(pk=execution.pk).update(updated_at=timezone.now() - timedelta(hours=3))
    assert engine.close_abandoned() == 1
    execution.refresh_from_db()
    fresh.refresh_from_db()
    assert (execution.status, execution.failure, fresh.status) == ("FAILED", "error", "RUNNING")


def test_a_saved_report_runs_as_it_was_saved(site, keeper):
    client = site.client(keeper)
    body = {"report": "stock_balance", "name": "Mine", "columns": ["sku", "on_hand"], "mode": "combined"}
    saved = client.post("/api/v1/saved-reports/", body, format="json").json()
    answer = export(site, keeper, "csv", **saved["params"])
    assert answer.status_code == 200, answer.content
    assert text_of("csv", answer.content).splitlines()[0].count(",") == 1  # the two columns saved


def test_a_feet_inches_unit_is_written_so_in_every_file(site, keeper):
    """CR-103: PDF shows feet and inches; Excel keeps the number for sums and adds the text beside it."""
    world = site.world
    UOM.objects.filter(pk=world.each.pk).update(uom_class="LENGTH", decimals_allowed=True, display_format="ft-in")
    world.post("RECEIPT", world.line(Decimal("0.5"), target=world.a, unit_cost=Decimal(2)))
    assert "100′-6″" in export(site, keeper, "pdf").content.decode("latin-1") + text_of(
        "pdf", export(site, keeper, "pdf").content
    )
    sheet = load_workbook(io.BytesIO(export(site, keeper, "xlsx").content), read_only=True)["Report"]
    values = [value for row in sheet.iter_rows(values_only=True) for value in row]
    assert "100′-6″" in values and 100.5 in values and "On hand (ft-in)" in values
