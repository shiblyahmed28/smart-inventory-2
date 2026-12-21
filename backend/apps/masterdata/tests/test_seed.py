"""The demo seeder: both organizations get units, conversions, categories and item types; a second run adds nothing."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.core.management import call_command

from apps.masterdata import services as md
from apps.masterdata.models import (
    UOM,
    Category,
    CustomFieldDefinition,
    CustomFieldValue,
    Item,
    ItemType,
    Party,
    SkuCounter,
    Supplier,
    UOMConversion,
)
from core.organizations.models import Organization

pytestmark = pytest.mark.django_db


@pytest.fixture
def demo():
    call_command("seed_demo", "--only", "organizations")
    call_command("seed_demo", "--only", "masterdata")
    return Organization.objects.get(code="SPECTRUM-DEMO")


def test_the_demo_units_and_the_box_of_twelve(demo):
    codes = set(UOM.objects.filter(organization=demo).values_list("code", flat=True))
    assert codes == {"PCS", "BOX", "KG", "G", "L", "ML", "M", "CM", "SET", "PAIR", "REAM", "DOZEN", "ROLL"}
    box, pcs = (UOM.objects.get(organization=demo, code=c) for c in ("BOX", "PCS"))
    assert md.convert(Decimal("2"), box, pcs) == Decimal("24.000000")
    assert UOM.objects.get(organization=demo, code="PCS").name_bn == "পিস"


def test_the_category_tree_and_the_types(demo):
    paper = Category.objects.get(organization=demo, code="PAPER")
    stationery = Category.objects.get(organization=demo, code="STATIONERY")
    assert paper.parent_id == stationery.pk and paper.path == f"{stationery.path}{paper.pk}/" and paper.depth == 2
    assert set(ItemType.objects.filter(organization=demo).values_list("code", flat=True)) == {
        "CONSUMABLE", "ASSET", "SPARE",
    }  # fmt: skip


def test_the_second_run_adds_nothing_and_both_organizations_are_seeded(demo):
    models = (UOM, UOMConversion, Category, ItemType, Item, CustomFieldDefinition, CustomFieldValue)
    before = [model.objects.count() for model in models]
    skus = set(Item.objects.values_list("code", flat=True))
    call_command("seed_demo", "--only", "masterdata")
    assert before == [model.objects.count() for model in models]
    assert skus == set(Item.objects.values_list("code", flat=True))
    assert UOM.objects.filter(organization__code="DEMO-2").count() == 13


def test_reset_removes_what_the_seeder_made(demo):
    from core.common.seeding import SeedContext, seeders

    (masterdata,) = seeders("masterdata")
    assert masterdata.reset is not None and masterdata.reset(SeedContext(profile="demo")) > 0
    assert not any(
        m.objects.exists() for m in (UOM, Category, ItemType, Item, CustomFieldDefinition, CustomFieldValue, SkuCounter)
    )
    call_command("seed_demo", "--only", "masterdata")  # and it can be seeded again
    assert UOM.objects.filter(organization=demo).count() == 13


def test_about_two_hundred_items_with_bangla_names_per_organization(demo):
    for code in ("SPECTRUM-DEMO", "DEMO-2"):
        rows = Item.objects.filter(organization__code=code)
        assert 190 <= rows.count() <= 230
        assert not rows.filter(name_bn="").exists()
        assert rows.values("code").distinct().count() == rows.count()  # every SKU is different
    assert Item.objects.filter(organization=demo, name_bn__contains="ল্যাপটপ").exists()


def test_the_eight_items_of_the_mockup_are_there(demo):
    for en, bn in (
        ("A4 Paper 80 gsm", "কাগজ"), ("Ball Pen Blue", "কলম"), ("Toner Cartridge HP 85A", "টোনার"),
        ("Laptop 14 inch i5", "ল্যাপটপ"), ("ONU Router Dual-band", "রাউটার"), ("Copper Cable 2.5 sq mm", "ক্যাবল"),
        ("Register Book 200 pages", "খাতা"), ("Stapler Medium", "স্ট্যাপলার"),
    ):  # fmt: skip
        item = Item.objects.get(organization=demo, name_en=en)
        assert bn in item.name_bn


def test_skus_follow_the_category_prefixes_and_the_types_set_the_tracking(demo):
    paper = Item.objects.get(organization=demo, name_en="A4 Paper 70 gsm")
    laptop = Item.objects.get(organization=demo, name_en="Laptop 14 inch i3")
    assert paper.code.startswith("PAP-") and laptop.code.startswith("COM-")
    assert (laptop.tracking_mode, laptop.is_returnable) == ("SERIALIZED", True)
    assert paper.tracking_mode == "BULK"
    toner = Item.objects.get(organization=demo, name_en="Toner Cartridge HP 12A")
    assert toner.tracking_mode == "LOT"


def test_the_demo_custom_fields_have_values(demo):
    fields = set(CustomFieldDefinition.objects.filter(organization=demo).values_list("code", flat=True))
    assert fields == {"warranty_months", "grade", "pack_note"}
    laptop = Item.objects.get(organization=demo, name_en="Laptop 14 inch i3")
    assert CustomFieldValue.objects.filter(entity_id=laptop.pk, definition__code="warranty_months").exists()
    assert not CustomFieldValue.objects.filter(
        definition__code="warranty_months", entity_id__in=Item.objects.filter(item_type__code="CONSUMABLE")
    ).exists()  # the warranty belongs to assets only


@pytest.fixture
def people(demo):
    call_command("seed_demo", "--only", "employees")
    call_command("seed_demo", "--only", "suppliers")
    call_command("seed_demo", "--only", "parties")
    return demo


def test_fifteen_suppliers_with_bangla_names_and_custom_fields(people):
    from apps.masterdata import selectors

    for code in ("SPECTRUM-DEMO", "DEMO-2"):
        rows = Supplier.objects.filter(organization__code=code)
        assert rows.count() == 15 and not rows.filter(name_bn="").exists()
        assert not rows.filter(rating__isnull=True).exists()
    sample = Supplier.objects.get(organization=people, code="SUP-0001")
    assert selectors.custom_values_for([sample], "SUPPLIER")[sample.pk]["payment_terms"] == "NET30"
    assert {f.code for f in CustomFieldDefinition.objects.filter(organization=people, entity="SUPPLIER")} == {
        "trade_licence", "payment_terms",
    }  # fmt: skip


def test_parties_for_every_unit_and_employee_and_five_customers(people):
    from core.accounts.models import Employee
    from core.organizations.models import OrgUnit

    parties = Party.objects.filter(organization=people)
    assert parties.filter(party_type="CUSTOMER").count() == 5
    assert parties.filter(employee__isnull=False).count() == Employee.objects.filter(organization=people).count() > 0
    assert parties.filter(org_unit__isnull=False).count() == OrgUnit.objects.filter(organization=people).count() > 0
    assert parties.filter(party_type="CUSTOMER", name_bn="").count() == 0
    employee = Employee.objects.filter(organization=people).first()
    assert employee is not None
    assert parties.get(employee=employee).display_name_en == employee.name_en


def test_the_supplier_and_party_seeders_are_idempotent_and_reset(people):
    from core.common.seeding import SeedContext, seeders

    before = (Supplier.objects.count(), Party.objects.count(), CustomFieldValue.objects.count())
    call_command("seed_demo", "--only", "suppliers")
    call_command("seed_demo", "--only", "parties")
    assert before == (Supplier.objects.count(), Party.objects.count(), CustomFieldValue.objects.count())
    for name in ("parties", "suppliers"):
        (seeder,) = seeders(name)
        assert seeder.reset is not None and seeder.reset(SeedContext(profile="demo")) > 0
    assert not (Supplier.objects.exists() or Party.objects.exists())
    assert CustomFieldDefinition.objects.filter(entity="SUPPLIER").count() == 0
