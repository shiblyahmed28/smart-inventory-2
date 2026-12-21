"""Opening stock from a sheet (6.1): a bad row shows in the dry run, and the fixed file posts once."""

from __future__ import annotations

import pytest

from apps.imports import services
from apps.inventory import selectors
from apps.inventory.services import defaults
from apps.masterdata import services as md
from apps.warehouses import services as wh
from core.common.exceptions import ApiError

pytestmark = pytest.mark.django_db
KIND = "OPENING_STOCK"


def posted(org) -> list:
    return list(selectors.transactions(org, None, {}))


@pytest.fixture
def stock(actor, org, base_data):
    defaults.ensure_defaults(org)
    warehouse = wh.create_warehouse(actor, org, {"code": "WH-A", "name_en": "Store"})
    wh.create_location(actor, warehouse, {"code": "A"})
    kind = {"category": base_data["category"].pk, "item_type": base_data["item_type"].pk}
    paper, pen = (md.create_item(actor, org, {"name_en": name, **kind}) for name in ("Paper", "Pen"))
    return paper, pen


def row(item, qty: str = "5", **extra: str) -> dict[str, str]:
    return {"warehouse": "WH-A", "location": "A", "sku": item.code, "qty": qty, "unit_cost": "2", **extra}


def test_a_bad_row_shows_in_the_dry_run_and_the_fixed_file_posts_once(run, sheet, actor, org, stock):
    paper, pen = stock
    job = run(KIND, sheet(KIND, [row(paper), row(pen, unit_cost="")]))
    assert (job.status, job.created_count, job.error_count) == ("VALIDATED", 1, 1)
    bad = job.rows.get(outcome="ERROR")
    assert bad.row_number == 3 and bad.errors[0]["column"] == "unit_cost" and bad.errors[0]["code"] == "cost_required"
    assert not posted(org), "a dry run writes nothing"
    with pytest.raises(ApiError):
        services.start_commit(actor, job)

    fixed = sheet(KIND, [row(paper), row(pen, "7")])
    done = run(KIND, fixed, commit=True)
    assert (done.status, done.created_count, done.error_count) == ("COMPLETED", 2, 0), done.failure
    [txn] = posted(org)
    assert txn.txn_type == "OPENING" and txn.number.endswith("000001") and txn.lines.count() == 2
    assert {r.record_id for r in done.rows.all()} == {txn.pk}
    assert sorted(int(b.on_hand) for b in selectors.stock_balances(org, None, {})) == [5, 7]

    again = run(KIND, fixed)  # the same file: every row is now already opened
    assert again.error_count == 2 and again.rows.first().errors[0]["code"] == "already_opened"
    assert len(posted(org)) == 1


def test_the_same_file_is_not_posted_twice_even_when_more_openings_are_allowed(run, sheet, actor, org, stock):
    from core.settings_registry import services as settings_services

    paper, _ = stock
    settings_services.set_value(actor, "inventory.allow_additional_opening", True, organization=org)
    content = sheet(KIND, [row(paper)])
    run(KIND, content, commit=True)
    with pytest.raises(ApiError) as raised:
        services.start_commit(actor, run(KIND, content))
    assert raised.value.code == "already_imported" and len(posted(org)) == 1


def test_row_by_row_posts_the_good_rows_as_one_document(run, sheet, org, stock):
    paper, pen = stock
    rows = [row(paper), row(pen, location="NOPE"), row(pen)]
    job = run(KIND, sheet(KIND, rows), mode="PER_ROW", commit=True)
    assert (job.status, job.created_count, job.error_count) == ("COMPLETED", 2, 1), job.failure
    [txn] = posted(org)
    assert txn.lines.count() == 2


def test_the_same_line_twice_in_a_file_is_refused(run, sheet, stock):
    paper, _ = stock
    job = run(KIND, sheet(KIND, [row(paper), row(paper)]))
    assert [r.errors[0]["code"] for r in job.rows.filter(outcome="ERROR")] == ["duplicate_in_file"]


def test_there_is_a_template_and_no_export(actor, org, stock):
    content = services.template_file(actor, org, KIND)
    assert content[:2] == b"PK"
    with pytest.raises(ApiError) as raised:
        services.export_file(actor, org, KIND)
    assert raised.value.status_code == 404
