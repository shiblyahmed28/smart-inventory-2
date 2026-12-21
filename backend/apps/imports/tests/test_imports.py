"""Imports through the services: dry run, commit, upsert, round trip, errors (3.5)."""

from __future__ import annotations

import io

import pytest
from openpyxl import load_workbook

from apps.imports import services, workbook
from apps.imports.entities import ENTITIES
from apps.imports.models import ImportJob, ImportJobRow
from apps.masterdata import models as m
from apps.masterdata import services as md
from apps.warehouses import services as wh
from apps.warehouses.models import Warehouse
from core.audit.models import AuditLog
from core.common.exceptions import InvalidState, NotFoundError, PermissionDeniedError, UnprocessableError

from .conftest import item_row

pytestmark = pytest.mark.django_db


def outcomes(job: ImportJob) -> list[str]:
    return [r.outcome for r in ImportJobRow.objects.filter(job=job).order_by("row_number")]


class TestDryRun:
    def test_writes_nothing(self, org, base_data, sheet, run):
        before = (m.Item.objects.count(), AuditLog.objects.count(), m.SkuCounter.objects.count())
        job = run("ITEM", sheet("ITEM", [item_row(name_en="One"), item_row(name_en="Two")]))
        assert job.status == "VALIDATED" and job.created_count == 2 and job.error_count == 0
        assert outcomes(job) == ["CREATE", "CREATE"]
        assert (m.Item.objects.count(), AuditLog.objects.count(), m.SkuCounter.objects.count()) == (
            before[0], before[1] + 1, before[2],  # only the "uploaded" audit entry of the job itself
        )  # fmt: skip

    def test_finds_the_same_errors_a_commit_would(self, org, base_data, sheet, run):
        job = run(
            "ITEM",
            sheet(
                "ITEM", [item_row(), item_row(name_en="Bad", category="NOPE"), item_row(name_en="Bad2", base_uom="XX")]
            ),
        )
        assert outcomes(job) == ["CREATE", "ERROR", "ERROR"]
        rows = list(ImportJobRow.objects.filter(job=job, outcome="ERROR").order_by("row_number"))
        assert rows[0].errors[0]["column"] == "category" and rows[0].errors[0]["code"] == "not_found"
        assert rows[1].errors[0]["column"] == "base_uom"
        assert rows[0].errors[0]["message_bn"]  # every message has Bangla too

    def test_a_parent_category_made_earlier_in_the_file_is_found(self, org, sheet, run):
        content = sheet("CATEGORY", [{"path": "A/B", "name_en": "B"}, {"path": "A", "name_en": "A"}])  # child first
        job = run("CATEGORY", content)
        assert job.error_count == 0 and job.created_count == 2
        assert m.Category.objects.filter(organization=org).count() == 0

    def test_a_row_that_repeats_an_earlier_one_is_an_error(self, org, base_data, sheet, run):
        job = run("ITEM", sheet("ITEM", [item_row(sku="STA-00100"), item_row(sku="STA-00100", name_en="Again")]))
        assert outcomes(job) == ["CREATE", "ERROR"]
        assert ImportJobRow.objects.get(job=job, row_number=3).errors[0]["code"] == "duplicate_in_file"


class TestCommit:
    def test_creates_through_the_services(self, org, actor, base_data, sheet, run):
        job = run(
            "ITEM",
            sheet(
                "ITEM",
                [
                    item_row(name_en="Paper", name_bn="কাগজ", legacy_code="PL-1", standard_cost="450.50"),
                    item_row(name_en="Pen", sku="STA-00500", tracking_mode="LOT", is_returnable="yes"),
                ],
            ),
            commit=True,
        )
        assert job.status == "COMPLETED" and job.created_count == 2 and job.committed_at
        paper = m.Item.objects.get(organization=org, name_en="Paper")
        assert paper.code.startswith("STA-") and paper.name_bn == "কাগজ" and str(paper.standard_cost) == "450.500000"
        pen = m.Item.objects.get(organization=org, code="STA-00500")
        assert pen.tracking_mode == "LOT" and pen.is_returnable
        assert AuditLog.objects.filter(action="masterdata.item.created").count() == 2  # the services audited them
        assert ImportJobRow.objects.get(job=job, row_number=2).record_id == paper.pk

    def test_a_second_import_of_the_same_file_changes_nothing(self, org, base_data, sheet, run):
        content = sheet("ITEM", [item_row(name_en="Paper", sku="STA-00001"), item_row(name_en="Pen", sku="STA-00002")])
        run("ITEM", content, commit=True)
        audits = AuditLog.objects.count()
        again = run("ITEM", content, commit=True)
        assert (again.created_count, again.updated_count, again.unchanged_count) == (0, 0, 2)
        assert m.Item.objects.filter(organization=org).count() == 2
        assert AuditLog.objects.filter(action="masterdata.item.updated").count() == 0
        assert AuditLog.objects.count() == audits + 2  # only the second job's own "uploaded" and "committed"

    def test_the_same_file_again_warns_that_it_was_imported(self, org, actor, base_data, sheet, run):
        content = sheet("ITEM", [item_row(sku="STA-00001")])
        assert run("ITEM", content, commit=True).warnings == []
        again = services.create_job(actor, org, "ITEM", "ALL_OR_NOTHING", "again.xlsx", content)
        assert [w["code"] for w in again.warnings] == ["already_imported"]
        assert again.warnings[0]["message_bn"]

    def test_changes_an_existing_item_and_only_what_changed(self, org, actor, base_data, sheet, run):
        item = md.create_item(
            actor,
            org,
            {"name_en": "Paper", "category": base_data["category"].pk, "item_type": base_data["item_type"].pk},
        )
        job = run("ITEM", sheet("ITEM", [item_row(sku=item.code, name_en="Paper A4", name_bn="কাগজ")]), commit=True)
        assert (job.updated_count, job.created_count) == (1, 0)
        item.refresh_from_db()
        assert (item.name_en, item.name_bn) == ("Paper A4", "কাগজ")
        change = AuditLog.objects.filter(action="masterdata.item.updated").latest("at").changes
        assert set(change["after"]) == {"name_en", "name_bn"}  # a partial update: nothing else was touched

    def test_an_item_is_found_by_its_old_code_when_the_sku_is_empty(self, org, actor, base_data, sheet, run):
        item = md.create_item(
            actor,
            org,
            {
                "name_en": "Paper",
                "legacy_code": "PL-9",
                "category": base_data["category"].pk,
                "item_type": base_data["item_type"].pk,
            },
        )
        job = run("ITEM", sheet("ITEM", [item_row(legacy_code="PL-9", name_en="Paper renamed")]), commit=True)
        assert job.updated_count == 1 and m.Item.objects.get(pk=item.pk).name_en == "Paper renamed"
        job = run("ITEM", sheet("ITEM", [item_row(legacy_code="PL-9", sku="STA-77777")]))
        assert ImportJobRow.objects.get(job=job).errors[0]["code"] == "sku_mismatch"

    def test_all_or_nothing_refuses_a_file_with_errors(self, org, actor, base_data, sheet, run):
        job = run("ITEM", sheet("ITEM", [item_row(), item_row(category="NOPE")]))
        with pytest.raises(UnprocessableError) as caught:
            services.start_commit(actor, job)
        assert caught.value.code == "has_errors"
        assert m.Item.objects.filter(organization=org).count() == 0

    def test_per_row_imports_the_good_rows_and_reports_the_bad(self, org, actor, base_data, sheet, run):
        job = run(
            "ITEM",
            sheet("ITEM", [item_row(name_en="Good"), item_row(name_en="Bad", category="NOPE")]),
            mode="PER_ROW",
            commit=True,
        )
        assert job.status == "COMPLETED" and (job.created_count, job.error_count) == (1, 1)
        assert list(m.Item.objects.filter(organization=org).values_list("name_en", flat=True)) == ["Good"]

    def test_all_or_nothing_undoes_everything_when_the_data_changed_since_the_check(
        self, org, actor, base_data, sheet, run
    ):
        job = run(
            "ITEM",
            sheet(
                "ITEM",
                [
                    item_row(name_en="One", sku="STA-00001"),
                    item_row(name_en="Two", sku="STA-00002", legacy_code="PL-X"),
                ],
            ),
        )
        md.create_item(
            actor,
            org,
            {
                "name_en": "Sneaked in",
                "sku": "STA-00900",
                "legacy_code": "PL-X",
                "category": base_data["category"].pk,
                "item_type": base_data["item_type"].pk,
            },
        )
        services.start_commit(actor, job)
        job = services.run_commit(job.pk, actor.pk)
        assert job.status == "FAILED" and "Nothing was imported" in job.failure
        assert not m.Item.objects.filter(organization=org, code="STA-00001").exists()

    def test_a_job_is_committed_once(self, org, actor, base_data, sheet, run):
        job = run("ITEM", sheet("ITEM", [item_row()]), commit=True)
        with pytest.raises(InvalidState):
            services.start_commit(actor, job)
        assert services.run_commit(job.pk, actor.pk).created_count == 1  # a repeated task delivery does nothing
        assert m.Item.objects.filter(organization=org).count() == 1

    def test_discard(self, org, actor, base_data, sheet, run):
        job = run("ITEM", sheet("ITEM", [item_row()]))
        assert services.discard(actor, job).status == "DISCARDED"
        with pytest.raises(InvalidState):
            services.start_commit(actor, job)


class TestEntities:
    def test_units_conversions_and_types(self, org, sheet, run):
        run("UOM", sheet("UOM", [
            {"code": "PCS", "name_en": "Piece", "uom_class": "COUNT"},
            {"code": "BOX", "name_en": "Box", "uom_class": "count", "decimals_allowed": "no"},
            {"code": "KG", "name_en": "Kilogram", "name_bn": "কেজি", "uom_class": "WEIGHT", "decimals_allowed": "yes"},
        ]), commit=True)  # fmt: skip
        assert m.UOM.objects.get(organization=org, code="KG").decimals_allowed is True
        run("CONVERSION", sheet("CONVERSION", [{"from_uom": "box", "to_uom": "pcs", "factor": "12"}]), commit=True)
        rule = m.UOMConversion.objects.get(organization=org)
        assert (rule.from_uom.code, rule.to_uom.code, rule.factor) == ("BOX", "PCS", 12)
        job = run(
            "CONVERSION", sheet("CONVERSION", [{"from_uom": "BOX", "to_uom": "PCS", "factor": "24"}]), commit=True
        )
        assert job.updated_count == 1 and m.UOMConversion.objects.get().factor == 24
        run(
            "ITEM_TYPE",
            sheet(
                "ITEM_TYPE",
                [{"code": "ASSET", "name_en": "Asset", "default_tracking_mode": "SERIALIZED", "default_uom": "PCS"}],
            ),
            commit=True,
        )
        assert (
            m.ItemType.objects.get(organization=org, code="ASSET").default_uom_id
            == m.UOM.objects.get(organization=org, code="PCS").pk
        )

    def test_categories_by_path(self, org, sheet, run):
        job = run("CATEGORY", sheet("CATEGORY", [
            {"path": "ELEC/CABLES/POWER", "name_en": "Power cables"},
            {"path": "ELEC", "name_en": "Electrical", "sku_prefix": "ELE"},
            {"path": "ELEC/CABLES", "name_en": "Cables"},
        ]), commit=True)  # fmt: skip
        assert job.status == "COMPLETED" and job.created_count == 3
        power = m.Category.objects.get(organization=org, code="POWER")
        assert power.parent_id is not None and m.Category.objects.get(pk=power.parent_id).code == "CABLES"
        assert power.path.count("/") == 4  # /id/id/id/
        moved = run("CATEGORY", sheet("CATEGORY", [{"path": "POWER", "name_en": "Power cables"}]))
        assert ImportJobRow.objects.get(job=moved).errors[0]["code"] == "moved"
        missing = run("CATEGORY", sheet("CATEGORY", [{"path": "NOPE/CHILD", "name_en": "x"}]))
        assert ImportJobRow.objects.get(job=missing).errors[0]["code"] == "parent_not_found"

    def test_brands_manufacturers_suppliers_and_parties(self, org, sheet, run):
        run("BRAND", sheet("BRAND", [{"code": "ACME", "name_en": "Acme", "country": "BD"}]), commit=True)
        run("MANUFACTURER", sheet("MANUFACTURER", [{"code": "MFG", "name_en": "Maker"}]), commit=True)
        run(
            "SUPPLIER",
            sheet(
                "SUPPLIER", [{"code": "SUP-1", "name_en": "Padma", "name_bn": "পদ্মা", "rating": "4", "phone": "02-1"}]
            ),
            commit=True,
        )
        supplier = m.Supplier.objects.get(organization=org, code="SUP-1")
        assert (supplier.rating, supplier.name_bn) == (4, "পদ্মা")
        run(
            "PARTY",
            sheet("PARTY", [{"party_type": "customer", "name_en": "Port Office", "name_bn": "বন্দর অফিস"}]),
            commit=True,
        )
        assert m.Party.objects.get(organization=org, name_en="Port Office").party_type == "CUSTOMER"
        again = run(
            "PARTY", sheet("PARTY", [{"party_type": "CUSTOMER", "name_en": "port office", "phone": "1"}]), commit=True
        )
        assert again.updated_count == 1 and m.Party.objects.filter(organization=org, party_type="CUSTOMER").count() == 1
        bad = run("PARTY", sheet("PARTY", [{"party_type": "USER", "name_en": "x"}]))
        assert ImportJobRow.objects.get(job=bad).errors[0]["code"] == "not_a_choice"  # linked parties are not imported

    def test_custom_field_columns_for_items_and_suppliers(self, org, actor, base_data, sheet, run):
        md.create_custom_field(
            actor,
            org,
            {
                "entity": "ITEM",
                "code": "grade",
                "label_en": "Grade",
                "data_type": "CHOICE",
                "choices": [{"value": "A", "label_en": "A"}, {"value": "B", "label_en": "B"}],
            },
        )
        md.create_custom_field(
            actor, org, {"entity": "ITEM", "code": "warranty", "label_en": "Warranty", "data_type": "NUMBER"}
        )
        md.create_custom_field(
            actor, org, {"entity": "SUPPLIER", "code": "licence", "label_en": "Licence", "data_type": "TEXT"}
        )
        job = run(
            "ITEM", sheet("ITEM", [item_row(sku="STA-00001", **{"cf.grade": "A", "cf.warranty": "12"})]), commit=True
        )
        assert job.status == "COMPLETED"
        item = m.Item.objects.get(organization=org, code="STA-00001")
        values = {v.definition.code: v.value for v in m.CustomFieldValue.objects.filter(entity_id=item.pk)}
        assert values == {"grade": "A", "warranty": "12"}
        bad = run("ITEM", sheet("ITEM", [item_row(sku="STA-00002", **{"cf.grade": "Z"})]))
        error = ImportJobRow.objects.get(job=bad).errors[0]
        assert error["column"] == "cf.grade" and error["code"] == "not_a_choice"
        run("SUPPLIER", sheet("SUPPLIER", [{"code": "S1", "name_en": "S", "cf.licence": "TL-1"}]), commit=True)
        assert m.CustomFieldValue.objects.get(entity_id=m.Supplier.objects.get(code="S1").pk).value == "TL-1"
        # a cleared cell clears the value
        only_grade = ["sku", "name_en", "category", "item_type", "cf.grade"]
        run("ITEM", sheet("ITEM", [item_row(sku="STA-00001", **{"cf.grade": ""})], columns=only_grade), commit=True)
        assert {v.definition.code for v in m.CustomFieldValue.objects.filter(entity_id=item.pk)} == {"warranty"}

    def test_warehouse_custom_fields_are_columns_and_a_required_one_is_asked_for(
        self, org, actor, base_data, sheet, run
    ):
        md.create_custom_field(
            actor,
            org,
            {"entity": "WAREHOUSE", "code": "fire_cert", "label_en": "Fire certificate", "data_type": "TEXT"},
        )
        job = run(
            "WAREHOUSE", sheet("WAREHOUSE", [{"code": "WH-X", "name_en": "X", "cf.fire_cert": "FC-1"}]), commit=True
        )
        assert job.status == "COMPLETED"
        warehouse = Warehouse.objects.get(organization=org, code="WH-X")
        assert [v.value for v in m.CustomFieldValue.objects.filter(entity_id=warehouse.pk)] == ["FC-1"]
        # a required field makes a row without it an error on that column, not a silent half-import
        md.create_custom_field(
            actor,
            org,
            {"entity": "WAREHOUSE", "code": "owner", "label_en": "Owner", "data_type": "TEXT", "is_required": True},
        )
        bad = run("WAREHOUSE", sheet("WAREHOUSE", [{"code": "WH-Y", "name_en": "Y"}]))
        assert ImportJobRow.objects.get(job=bad).errors[0]["column"] == "cf.owner"
        assert not Warehouse.objects.filter(organization=org, code="WH-Y").exists()


class TestRoundTrip:
    def test_export_then_import_changes_nothing_for_every_kind(self, org, actor, base_data, run):
        md.create_custom_field(
            actor, org, {"entity": "ITEM", "code": "grade", "label_en": "Grade", "data_type": "TEXT"}
        )
        md.create_conversion(
            actor,
            org,
            {
                "from_uom": md.create_uom(actor, org, {"code": "BOX", "name_en": "Box", "uom_class": "COUNT"}).pk,
                "to_uom": base_data["uom"].pk,
                "factor": "12.500",
            },
        )
        brand = md.create_brand(actor, org, {"code": "ACME", "name_en": "Acme", "country": "BD"})
        md.create_manufacturer(actor, org, {"code": "MFG", "name_en": "Maker"})
        child = md.create_category(
            actor, org, {"code": "PAPER", "name_en": "Paper", "parent": base_data["category"].pk}
        )
        item = md.create_item(
            actor,
            org,
            {
                "name_en": "Paper",
                "name_bn": "কাগজ",
                "category": child.pk,
                "item_type": base_data["item_type"].pk,
                "brand": brand.pk,
                "legacy_code": "PL-1",
                "standard_cost": "10.50",
                "shelf_life_days": 30,
                "custom_fields": {"grade": "A"},
            },
        )
        md.set_item_active(
            actor,
            md.create_item(
                actor, org, {"name_en": "Old", "category": child.pk, "item_type": base_data["item_type"].pk}
            ),
            False,
        )
        md.create_supplier(actor, org, {"code": "SUP", "name_en": "Supplier", "rating": 3, "email": "a@b.test"})
        md.create_party(actor, org, {"party_type": "CUSTOMER", "name_en": "Client", "phone": "1", "notes": "n"})
        store = wh.create_warehouse(actor, org, {"code": "WH-A", "name_en": "Store", "latitude": "23.7"})
        wh.create_location(actor, store, {"code": "A", "name_bn": "জোন", "capacity_weight": "12.5"})
        before = AuditLog.objects.filter(action__startswith="masterdata.").count()
        for key, entity in ENTITIES.items():
            if not entity.can_export:  # opening stock (6.1): a ledger is not exported to be imported back
                continue
            columns = entity.columns(org)
            content = workbook.build_export(columns, entity.export_rows(org))
            job = run(key, content, commit=True)
            assert job.status == "COMPLETED", (key, job.failure)
            assert (job.created_count, job.updated_count, job.error_count) == (0, 0, 0), key
            assert job.unchanged_count == job.row_count > 0, key
        assert AuditLog.objects.filter(action__startswith="masterdata.").count() == before
        assert m.Item.objects.get(pk=item.pk).standard_cost == 10.5


class TestFiles:
    def test_a_template_has_the_columns_an_example_and_lists(self, org, actor):
        for key in ENTITIES:
            book = load_workbook(io.BytesIO(services.template_file(actor, org, key)))
            assert book.sheetnames == ["Data", "Help", "Lists"]
            header = [c.value for c in book["Data"][1]]
            assert header == [c.header for c in ENTITIES[key].columns(org)]
            assert str(book["Data"][2][0].value).startswith("#")
        item_sheet = load_workbook(io.BytesIO(services.template_file(actor, org, "ITEM")))["Data"]
        assert item_sheet.data_validations.dataValidation  # drop-downs for the fixed lists
        assert "Name (English) / নাম (ইংরেজি)" in [c.value for c in item_sheet[1]]

    def test_a_template_with_only_its_example_row_is_refused_as_empty(self, org, actor):
        template = services.template_file(actor, org, "UOM")
        with pytest.raises(workbook.FileProblem) as caught:
            services.create_job(actor, org, "UOM", "ALL_OR_NOTHING", "t.xlsx", template)
        assert caught.value.code == "no_rows"  # the grey "#" example row is a comment

    def test_headers_may_be_keys_english_or_bangla(self, org, actor):
        book = load_workbook(io.BytesIO(workbook.build_export(ENTITIES["UOM"].columns(org), [])))
        sheet = book["Data"]
        sheet.delete_rows(1)
        sheet.append(["code", "Name (English)", "শ্রেণি"])
        sheet.append(["PCS", "Piece", "COUNT"])
        out = io.BytesIO()
        book.save(out)
        job = services.create_job(actor, org, "UOM", "ALL_OR_NOTHING", "h.xlsx", out.getvalue())
        assert job.columns == ["code", "name_en", "uom_class"] and job.row_count == 1

    @pytest.mark.parametrize(
        ("content", "name", "code"),
        [
            (b"", "x.xlsx", "not_a_workbook"),
            (b"not a workbook", "x.xlsx", "not_a_workbook"),
            (b"\xff\xfe\x00", "x.csv", "not_utf8"),
            (b"code,name\nA,B\n", "x.csv", "missing_columns"),
            (b"", "x.csv", "empty_file"),
        ],
    )
    def test_files_that_cannot_be_used(self, org, actor, content, name, code):
        with pytest.raises(workbook.FileProblem) as caught:
            services.create_job(actor, org, "UOM", "ALL_OR_NOTHING", name, content)
        assert caught.value.code == code and caught.value.message_bn

    def test_csv_is_accepted(self, org, actor):
        csv_file = "Code,Name (English),Class\nPCS,Piece,COUNT\n".encode("utf-8-sig")
        job = services.create_job(actor, org, "UOM", "ALL_OR_NOTHING", "u.csv", csv_file)
        assert job.row_count == 1

    def test_too_many_rows(self, org, actor, sheet, monkeypatch):
        monkeypatch.setattr(workbook, "MAX_ROWS", 2)
        with pytest.raises(workbook.FileProblem) as caught:
            services.create_job(
                actor,
                org,
                "UOM",
                "ALL_OR_NOTHING",
                "u.xlsx",
                sheet("UOM", [{"code": f"U{i}", "name_en": "u", "uom_class": "COUNT"} for i in range(3)]),
            )
        assert caught.value.code == "too_many_rows"

    def test_the_error_file_lists_every_problem_in_both_languages_and_the_failed_rows(
        self, org, actor, base_data, sheet, run
    ):
        job = run("ITEM", sheet("ITEM", [item_row(), item_row(name_en="Bad", category="NOPE", tracking_mode="WRONG")]))
        book = load_workbook(io.BytesIO(services.error_file(actor, job)))
        errors = list(book["Errors"].iter_rows(values_only=True))
        assert errors[0][0].startswith("Row") and {r[0] for r in errors[1:]} == {3}
        assert {r[2] for r in errors[1:]} == {"not_found", "not_a_choice"} and all(r[3] and r[4] for r in errors[1:])
        data = list(book["Data"].iter_rows(values_only=True))
        assert len(data) == 2 and "Bad" in data[1]  # header + the failed row only: fix it and upload again

    def test_export_of_items_has_the_current_data(self, org, actor, base_data):
        md.create_item(
            actor,
            org,
            {"name_en": "Paper", "category": base_data["category"].pk, "item_type": base_data["item_type"].pk},
        )
        sheet = load_workbook(io.BytesIO(services.export_file(actor, org, "ITEM")))["Data"]
        rows = list(sheet.iter_rows(values_only=True))
        assert len(rows) == 2 and "Paper" in rows[1] and "STATIONERY" in rows[1]


class TestPermissions:
    def test_the_run_permission_alone_is_not_enough(self, two_orgs, org, sheet, base_data):
        only_run = two_orgs.new_user()
        from core.organizations.tests.fixtures import grant

        grant(only_run, org, ["imports.job.run"])
        with pytest.raises(PermissionDeniedError):
            services.create_job(only_run, org, "ITEM", "ALL_OR_NOTHING", "i.xlsx", sheet("ITEM", [item_row()]))
        with pytest.raises(PermissionDeniedError):
            services.export_file(only_run, org, "ITEM")  # exporting needs to see the data too

    def test_the_item_permissions_alone_are_not_enough(self, two_orgs, org, sheet, base_data):
        from core.organizations.tests.fixtures import grant

        user = two_orgs.new_user()
        grant(user, org, ["masterdata.item.create", "masterdata.item.edit", "masterdata.item.view"])
        with pytest.raises(PermissionDeniedError):
            services.create_job(user, org, "ITEM", "ALL_OR_NOTHING", "i.xlsx", sheet("ITEM", [item_row()]))

    def test_another_organizations_job_is_not_found(self, two_orgs, org, actor, sheet, base_data, run):
        job = run("ITEM", sheet("ITEM", [item_row()]))
        other = two_orgs.b
        with pytest.raises(NotFoundError):
            services._own(job, other.organization)
        assert not ImportJob.objects.for_org(other.organization).exists()


class TestHostileCells:
    """Review phase 3: text that looks like a formula, and cells the database would refuse."""

    def test_text_that_looks_like_a_formula_stays_text_and_round_trips(self, org, actor, run):
        evil = '=HYPERLINK("http://evil.test","click")'
        md.create_supplier(actor, org, {"code": "EV", "name_en": evil, "address": "+SUM(1)", "rating": 3})
        book = load_workbook(io.BytesIO(services.export_file(actor, org, "SUPPLIER")))["Data"]
        cells = [
            c for row in book.iter_rows(min_row=2) for c in row if isinstance(c.value, str) and c.value[:1] in "=+"
        ]
        assert cells and all(c.data_type == "s" for c in cells)  # never a formula
        job = run("SUPPLIER", services.export_file(actor, org, "SUPPLIER"))
        assert (job.created_count, job.updated_count, job.error_count, job.unchanged_count) == (0, 0, 0, 1)

    def test_the_error_file_keeps_formula_looking_text_as_text(self, org, actor, run):
        job = run("SUPPLIER", workbook_of_one_bad_supplier(org, name="=1+1"))
        data = load_workbook(io.BytesIO(services.error_file(actor, job)))["Data"]
        assert all(c.data_type == "s" for row in data.iter_rows(min_row=2) for c in row if c.value == "=1+1")

    def test_one_overlong_or_out_of_range_cell_is_a_row_error_not_a_failed_job(self, org, actor, sheet, run):
        rows = [
            {"code": "OK", "name_en": "Fine"},
            {"code": "LONG", "name_en": "Long phone", "phone": "0" * 31},
            {"code": "BIG", "name_en": "Big rating", "rating": "99999999999"},
        ]
        job = run("SUPPLIER", sheet("SUPPLIER", rows), mode="PER_ROW")
        assert job.status == "VALIDATED", job.failure
        assert (job.created_count, job.error_count) == (1, 2)
        job = run("SUPPLIER", sheet("SUPPLIER", rows), mode="PER_ROW", commit=True)
        assert job.status == "COMPLETED", job.failure
        assert (job.created_count, job.error_count) == (1, 2)
        assert m.Supplier.objects.filter(organization=org).count() == 1

    def test_an_out_of_range_cost_is_a_cell_error(self, org, actor, base_data, sheet, run):
        rows = [{"name_en": "Dear", "category": "STATIONERY", "item_type": "CONSUMABLE", "standard_cost": "1e15"}]
        job = run("ITEM", sheet("ITEM", rows))
        assert job.status == "VALIDATED", job.failure
        assert job.error_count == 1


def workbook_of_one_bad_supplier(org, name: str) -> bytes:
    columns = [c for c in ENTITIES["SUPPLIER"].columns(org) if c.key in ("code", "name_en", "rating")]
    return workbook.build_export(columns, [{"code": "BAD", "name_en": name, "rating": "9"}])


class TestRepeatedDelivery:
    def test_a_commit_that_already_started_is_never_run_again(self, org, actor, base_data, sheet, run):
        job = run("ITEM", sheet("ITEM", [item_row(name_en="No SKU given")]))
        services.start_commit(actor, job)
        ImportJob.objects.filter(pk=job.pk).update(started_at=job.created_at)  # the first delivery began, then died
        again = services.run_commit(job.pk, actor.pk)
        assert again.status == "FAILED" and "interrupted" in again.failure
        assert m.Item.objects.filter(organization=org).count() == 0

    def test_a_commit_runs_once_and_a_second_delivery_does_nothing(self, org, actor, base_data, sheet, run):
        job = run("ITEM", sheet("ITEM", [item_row(name_en="Only once")]), commit=True)
        assert job.status == "COMPLETED" and job.started_at is not None
        services.run_commit(job.pk, actor.pk)
        assert m.Item.objects.filter(organization=org).count() == 1
