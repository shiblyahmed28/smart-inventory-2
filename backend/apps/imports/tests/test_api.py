"""Endpoints of 3.5: /import-entities/, /import-templates/, /import-exports/, /import-jobs/ (2xx, 403, 404, 400)."""

from __future__ import annotations

import io
import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook

from apps.imports.models import ImportJob
from apps.masterdata import models as m
from apps.masterdata import services as md
from core.audit.models import AuditLog
from core.organizations.tests.fixtures import client_for, grant

from .conftest import item_row

pytestmark = pytest.mark.django_db

API = "/api/v1"
RUN = "imports.job.run"
ITEM_PERMS = ["masterdata.item.view", "masterdata.item.create", "masterdata.item.edit"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def uid(label: str) -> str:
    """The same label always gives the same Idempotency-Key (a UUID)."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, label))


def url(*parts: str) -> str:
    return f"{API}/" + "/".join(parts) + "/"


def upload(
    client,
    content: bytes,
    entity: str = "ITEM",
    mode: str | None = None,
    key: str | None = "00000000-0000-4000-8000-000000000001",
    name="f.xlsx",
):
    body = {"entity": entity, "file": SimpleUploadedFile(name, content, content_type=XLSX)}
    if mode:
        body["mode"] = mode
    return (
        client.post(url("import-jobs"), body, format="multipart", HTTP_IDEMPOTENCY_KEY=key)
        if key
        else client.post(url("import-jobs"), body, format="multipart")
    )


@pytest.fixture(autouse=True)
def tasks_run_at_once(monkeypatch):
    """A test's database transaction never commits, so `on_commit` would never fire: run the callback at once
    (the tasks themselves run eagerly in the test settings)."""
    monkeypatch.setattr("apps.imports.api.views.on_commit", lambda callback: callback())


@pytest.fixture
def client(two_orgs):
    return two_orgs.a.client


class TestEntitiesAndFiles:
    def test_lists_the_kinds_with_their_columns(self, client, org):
        rows = client.get(url("import-entities")).json()
        assert {r["key"] for r in rows} >= {"ITEM", "UOM", "CATEGORY", "SUPPLIER", "PARTY", "CONVERSION"}
        item = next(r for r in rows if r["key"] == "ITEM")
        assert item["label_bn"] and any(c["key"] == "name_en" and c["required"] for c in item["columns"])

    def test_a_template_and_an_export_download_as_workbooks(self, client, org, base_data, actor):
        md.create_item(
            actor,
            org,
            {"name_en": "Paper", "category": base_data["category"].pk, "item_type": base_data["item_type"].pk},
        )
        template = client.get(url("import-templates", "item"))
        assert template.status_code == 200 and template["Content-Type"] == XLSX
        assert "attachment" in template["Content-Disposition"] and template["X-Content-Type-Options"] == "nosniff"
        assert load_workbook(io.BytesIO(template.content)).sheetnames == ["Data", "Help", "Lists"]
        before = AuditLog.objects.filter(action="imports.export.downloaded").count()
        export = client.get(url("import-exports", "item"))
        assert export.status_code == 200
        assert "Paper" in [
            c.value for row in load_workbook(io.BytesIO(export.content))["Data"].iter_rows() for c in row
        ]
        assert AuditLog.objects.filter(action="imports.export.downloaded").count() == before + 1

    def test_an_unknown_kind_is_404(self, client):
        assert client.get(url("import-templates", "nope")).status_code == 404
        assert client.get(url("import-exports", "nope")).status_code == 404


class TestJobs:
    def test_upload_check_commit_with_the_background_tasks(self, client, org, base_data, sheet):
        created = upload(client, sheet("ITEM", [item_row(name_en="One"), item_row(name_en="Two")]))
        assert created.status_code == 201, created.content
        job_id = created.json()["id"]
        # tasks run eagerly in the tests: the check has already finished
        detail = client.get(url("import-jobs", job_id)).json()
        assert (detail["status"], detail["row_count"], detail["created_count"], detail["error_count"]) == (
            "VALIDATED",
            2,
            2,
            0,
        )
        assert m.Item.objects.filter(organization=org).count() == 0
        rows = client.get(url("import-jobs", job_id, "rows")).json()
        assert [r["outcome"] for r in rows["results"]] == ["CREATE", "CREATE"] and rows["count"] == 2
        assert client.get(url("import-jobs", job_id, "rows"), {"outcome": "ERROR"}).json()["count"] == 0
        done = client.post(url("import-jobs", job_id, "commit"), HTTP_IDEMPOTENCY_KEY=uid("c-1"))
        assert done.status_code == 202
        assert client.get(url("import-jobs", job_id)).json()["status"] == "COMPLETED"
        assert m.Item.objects.filter(organization=org).count() == 2
        assert client.get(url("import-jobs")).json()["count"] == 1

    def test_a_file_with_errors_has_an_error_file_and_cannot_be_committed(self, client, org, base_data, sheet):
        job_id = upload(client, sheet("ITEM", [item_row(category="NOPE")])).json()["id"]
        rows = client.get(url("import-jobs", job_id, "rows"), {"outcome": "ERROR"}).json()["results"]
        assert rows[0]["errors"][0]["column"] == "category" and rows[0]["errors"][0]["message_bn"]
        refused = client.post(url("import-jobs", job_id, "commit"), HTTP_IDEMPOTENCY_KEY=uid("c-2"))
        assert refused.status_code == 422 and refused.json()["error"]["code"] == "has_errors"
        errors = client.get(url("import-jobs", job_id, "error-file"))
        assert errors.status_code == 200 and errors["Content-Type"] == XLSX
        assert "Errors" in load_workbook(io.BytesIO(errors.content)).sheetnames

    def test_discard_and_a_second_commit(self, client, org, base_data, sheet):
        job_id = upload(client, sheet("ITEM", [item_row()])).json()["id"]
        assert (
            client.post(url("import-jobs", job_id, "discard"), HTTP_IDEMPOTENCY_KEY=uid("d-1")).json()["status"]
            == "DISCARDED"
        )
        assert client.post(url("import-jobs", job_id, "commit"), HTTP_IDEMPOTENCY_KEY=uid("d-2")).status_code == 409

    def test_the_same_idempotency_key_returns_the_first_answer(self, client, org, base_data, sheet):
        content = sheet("ITEM", [item_row()])
        first = upload(client, content, key=uid("same"))
        again = upload(client, content, key=uid("same"))
        assert again.status_code == first.status_code == 201 and again.json()["id"] == first.json()["id"]
        assert ImportJob.objects.filter(organization=org).count() == 1

    def test_mutating_calls_need_an_idempotency_key(self, client, org, base_data, sheet):
        assert upload(client, sheet("ITEM", [item_row()]), key=None).status_code == 400

    def test_a_warning_when_the_same_file_was_imported(self, client, org, base_data, sheet):
        content = sheet("ITEM", [item_row(sku="STA-00001")])
        first = upload(client, content, key=uid("a")).json()["id"]
        client.post(url("import-jobs", first, "commit"), HTTP_IDEMPOTENCY_KEY=uid("a-c"))
        again = upload(client, content, key=uid("b")).json()
        assert [w["code"] for w in again["warnings"]] == ["already_imported"]
        assert client.get(url("import-jobs", again["id"], "rows")).json()["results"][0]["outcome"] == "UNCHANGED"

    @pytest.mark.parametrize(
        ("body", "field"),
        [
            ({"entity": "NOPE"}, "entity"),
            ({"entity": "ITEM", "mode": "SOMETIMES"}, "mode"),
            ({"entity": "ITEM"}, "file"),
        ],
    )
    def test_bad_input_is_400(self, client, body, field):
        if "file" not in body and field != "file":
            body = {**body, "file": SimpleUploadedFile("f.xlsx", b"x")}
        response = client.post(url("import-jobs"), body, format="multipart", HTTP_IDEMPOTENCY_KEY=uid("bad"))
        assert response.status_code == 400
        assert field in str(response.json()["error"]["details"])

    def test_a_file_that_is_not_a_workbook_is_400_with_a_reason(self, client):
        response = upload(client, b"not a workbook", key=uid("x"))
        error = response.json()["error"]
        assert response.status_code == 400 and error["code"] == "not_a_workbook" and error["message_bn"]


class TestPermissions:
    def test_a_member_without_the_permission_gets_403_everywhere(self, two_orgs, org):
        nobody = two_orgs.nobody(org)
        assert nobody.get(url("import-jobs")).status_code == 403
        assert nobody.get(url("import-entities")).status_code == 403
        assert nobody.get(url("import-templates", "item")).status_code == 403
        assert nobody.get(url("import-exports", "item")).status_code == 403
        assert upload(nobody, b"x").status_code == 403

    def test_the_run_permission_alone_cannot_import_items(self, two_orgs, org, sheet, base_data):
        only_run = two_orgs.with_permissions(org, [RUN])
        assert only_run.get(url("import-jobs")).status_code == 200
        refused = upload(only_run, sheet("ITEM", [item_row()]), key=uid("p1"))
        assert refused.status_code == 403
        assert only_run.get(url("import-exports", "item")).status_code == 403

    def test_the_item_permissions_alone_cannot_import_items(self, two_orgs, org, sheet, base_data):
        assert (
            upload(two_orgs.with_permissions(org, ITEM_PERMS), sheet("ITEM", [item_row()]), key=uid("p2")).status_code
            == 403
        )

    def test_run_plus_the_right_masterdata_permissions_can(self, two_orgs, org, sheet, base_data):
        client = two_orgs.with_permissions(org, [RUN, *ITEM_PERMS])
        assert upload(client, sheet("ITEM", [item_row()]), key=uid("p3")).status_code == 201
        # but not suppliers: that needs its own permission
        assert (
            upload(
                client, sheet("SUPPLIER", [{"code": "S", "name_en": "S"}]), entity="SUPPLIER", key=uid("p4")
            ).status_code
            == 403
        )

    def test_a_narrow_role_cannot_import(self, two_orgs, org, sheet, base_data):
        from core.organizations.services import create_org_unit

        unit = create_org_unit(None, org, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
        user = two_orgs.new_user()
        grant(user, org, [RUN, *ITEM_PERMS], "ORG_UNIT", default_org_unit=unit.pk)
        response = upload(client_for(user, org), sheet("ITEM", [item_row()]), key=uid("p5"))
        assert response.status_code == 403 and response.json()["error"]["code"] == "scope_too_narrow"

    def test_another_organizations_job_is_404_and_never_listed(self, two_orgs, org, sheet, base_data):
        job_id = upload(two_orgs.a.client, sheet("ITEM", [item_row()]), key=uid("iso")).json()["id"]
        other = two_orgs.b.client
        assert other.get(url("import-jobs")).json()["results"] == []
        for call in (
            other.get(url("import-jobs", job_id)),
            other.get(url("import-jobs", job_id, "rows")),
            other.get(url("import-jobs", job_id, "error-file")),
            other.post(url("import-jobs", job_id, "commit"), HTTP_IDEMPOTENCY_KEY=uid("x1")),
            other.post(url("import-jobs", job_id, "discard"), HTTP_IDEMPOTENCY_KEY=uid("x2")),
        ):
            assert call.status_code == 404

    def test_a_cross_organization_import_writes_only_to_the_active_organization(self, two_orgs, org, sheet, base_data):
        client = two_orgs.b.client
        # organization B has no units or categories: the same file is all errors there
        job_id = upload(client, sheet("ITEM", [item_row()]), key=uid("b1")).json()["id"]
        detail = client.get(url("import-jobs", job_id)).json()
        assert detail["error_count"] == 1 and m.Item.objects.filter(organization=two_orgs.b.organization).count() == 0


class TestReviewPhase3:
    def test_the_job_list_and_rows_show_only_the_kinds_the_person_may_view(self, two_orgs, org, sheet, actor, client):
        job = upload(
            client, sheet("SUPPLIER", [{"code": "S1", "name_en": "Padma", "phone": "02-1"}]), "SUPPLIER", key=uid("v1")
        )
        assert job.status_code == 201
        job_id = job.json()["id"]
        items_only = two_orgs.with_permissions(org, [RUN, "masterdata.item.view"])
        assert items_only.get(url("import-jobs")).json()["results"] == []
        assert items_only.get(url("import-jobs", job_id)).status_code == 404
        assert items_only.get(url("import-jobs", job_id, "rows")).status_code == 404
        with_suppliers = two_orgs.with_permissions(org, [RUN, "masterdata.supplier.view"])
        assert [j["id"] for j in with_suppliers.get(url("import-jobs")).json()["results"]] == [job_id]

    def test_a_template_needs_only_the_view_permission_of_its_kind(self, two_orgs, org):
        viewer = two_orgs.with_permissions(org, [RUN, "masterdata.item.view"])
        assert viewer.get(url("import-templates", "item")).status_code == 200
        assert viewer.get(url("import-templates", "supplier")).status_code == 403
