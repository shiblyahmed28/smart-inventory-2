"""Item search (3.2): names in English and Bangla, SKU, legacy code, searchable custom fields; trigram indexes."""

from __future__ import annotations

import pytest
from django.db import connection

from apps.masterdata import selectors
from apps.masterdata import services as md
from apps.masterdata.models import Item

pytestmark = pytest.mark.django_db


@pytest.fixture
def stock(actor, org, make_item):
    md.create_custom_field(
        actor, org,
        {"entity": "ITEM", "code": "colour", "label_en": "Colour", "data_type": "TEXT", "is_searchable": True},
    )  # fmt: skip
    md.create_custom_field(actor, org, {"entity": "ITEM", "code": "secret", "label_en": "Secret", "data_type": "TEXT"})
    return {
        "paper": make_item("A4 Paper", name_bn="এ-ফোর কাগজ", legacy_code="PL-2041", custom_fields={"colour": "white"}),
        "pen": make_item(
            "Ball Pen", name_bn="বল পয়েন্ট কলম", legacy_code="PL-77", custom_fields={"secret": "classified"}
        ),
        "toner": make_item("Toner Cartridge", name_bn="টোনার কার্ট্রিজ"),
    }


def found(org, term: str) -> set[str]:
    return set(selectors.search_items(selectors.items(org), term).values_list("name_en", flat=True))


def test_a_bangla_fragment_finds_the_item(org, stock):
    assert found(org, "কাগজ") == {"A4 Paper"}
    assert found(org, "পয়েন্ট") == {"Ball Pen"}  # the middle of a word
    assert found(org, "কার্ট্রিজ") == {"Toner Cartridge"}


def test_a_legacy_code_or_a_fragment_of_it_finds_the_item(org, stock):
    assert found(org, "PL-2041") == {"A4 Paper"}
    assert found(org, "pl-77") == {"Ball Pen"}  # any case
    assert found(org, "2041") == {"A4 Paper"}


def test_english_name_and_sku_fragments_in_any_case(org, stock):
    assert found(org, "pap") == {"A4 Paper"}
    assert found(org, "CARTRIDGE") == {"Toner Cartridge"}
    assert found(org, "ELE-00002") == {"Ball Pen"}
    assert found(org, "ele") == set(stock_names())


def stock_names():
    return ("A4 Paper", "Ball Pen", "Toner Cartridge")


def test_a_searchable_custom_field_is_searched_and_others_are_not(org, stock):
    assert found(org, "white") == {"A4 Paper"}
    assert found(org, "classified") == set()


def test_a_deactivated_searchable_field_is_not_searched(actor, org, stock):
    from apps.masterdata.models import CustomFieldDefinition

    md.set_custom_field_active(actor, CustomFieldDefinition.objects.get(code="colour"), False)
    assert found(org, "white") == set()


def test_special_characters_are_taken_literally(org, stock):
    assert found(org, "%") == set() and found(org, "_") == set() and found(org, "A4 P%") == set()


def test_an_empty_term_is_no_filter_and_nothing_leaks_between_organizations(two_orgs, org, stock):
    assert len(found(org, "  ")) == 3
    assert found(two_orgs.b.organization, "Paper") == set()


@pytest.fixture
def thousands(org, stock):
    """30000 more items, so that the planner's choice reflects a real catalogue (it scans small tables)."""
    template = stock["paper"]
    Item.objects.bulk_create(
        (
            Item(
                organization=org,
                code=f"FIL-{n:05d}",
                name_en=f"Filler {n}",
                name_bn=f"ফিলার {n}",
                legacy_code=f"L-{n:05d}",
                category=template.category,
                item_type=template.item_type,
                base_uom=template.base_uom,
                purchase_uom=template.base_uom,
                issue_uom=template.base_uom,
            )
            for n in range(30000)
        ),
        batch_size=5000,
    )
    with connection.cursor() as cursor:
        # A bulk load leaves the new rows in each GIN index's pending list until autovacuum flushes it, and the planner
        # adds the pending pages to the index's cost: whether this test passed depended on autovacuum's timing.
        for index in ("item_name_en_trgm", "item_name_bn_trgm", "item_legacy_code_trgm", "item_sku_trgm"):
            cursor.execute("SELECT gin_clean_pending_list(%s)", [index])
        cursor.execute("ANALYZE masterdata_item")


COLUMNS = {
    "item_name_en_trgm": ("name_en", "paper"),
    "item_name_bn_trgm": ("name_bn", "কাগজ"),
    "item_legacy_code_trgm": ("legacy_code", "PL-204"),
    "item_sku_trgm": ("code", "ELE-00002"),
}


def _plan(column: str, term: str) -> str:
    sql, params = Item.objects.filter(**{f"{column}__icontains": term}).query.sql_with_params()
    with connection.cursor() as cursor:
        cursor.execute("EXPLAIN " + sql, params)
        return "\n".join(row[0] for row in cursor.fetchall())


def test_every_trigram_index_can_serve_the_search(thousands):
    """`icontains` is `UPPER(col) LIKE UPPER('%term%')`, which is what the indexes are built on. With sequential scans
    switched off the planner has to use the trigram index of that column, so each index matches its query."""
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL enable_seqscan = off")
    for index, (column, term) in sorted(COLUMNS.items()):
        plan = _plan(column, term)
        assert index in plan, plan


@pytest.mark.parametrize("index", ["item_name_en_trgm", "item_legacy_code_trgm", "item_sku_trgm"])
def test_the_planner_chooses_the_trigram_index_on_a_real_catalogue(thousands, index):
    """Unprompted, on 30000 rows. (For a Bangla term it still prefers to scan at this size; the index is usable, as
    the test above shows, and `EXPLAIN` on a larger table will show whether it pays.)"""
    column, term = COLUMNS[index]
    assert index in _plan(column, term)
