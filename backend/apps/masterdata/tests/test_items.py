"""Items (3.2): SKU generation, units, uniqueness, the lock after movements (service and database), audit."""

from __future__ import annotations

import threading
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction

from apps.masterdata import services as md
from apps.masterdata.models import Item, SkuCounter
from core.audit.models import AuditLog
from core.common.exceptions import ConflictError, PermissionDeniedError, UnprocessableError, ValidationFailed
from core.organizations.tests.fixtures import grant
from core.settings_registry import services as settings_services

pytestmark = pytest.mark.django_db


def code_of(error: ValidationFailed) -> str:
    return str(error.details[0]["code"])


# ---------------------------------------------------------------- SKU
class TestSku:
    def test_the_sku_comes_from_the_category_prefix_and_counts_up(self, make_item):
        assert [make_item(f"Laptop {n}").code for n in range(3)] == ["ELE-00001", "ELE-00002", "ELE-00003"]

    def test_the_nearest_category_with_a_prefix_wins_then_the_type_then_ITM(self, actor, org, make_uom, make_item):
        root = md.create_category(actor, org, {"code": "ICT", "name_en": "ICT", "sku_prefix": "ict"})
        child = md.create_category(
            actor, org, {"code": "LAP", "name_en": "Laptops", "parent": root.pk, "sku_prefix": "ICT-LAP"}
        )
        grandchild = md.create_category(actor, org, {"code": "GAM", "name_en": "Gaming", "parent": child.pk})
        bare = md.create_category(actor, org, {"code": "BARE", "name_en": "Bare"})
        typed = md.create_item_type(
            actor, org, {"code": "T", "name_en": "T", "sku_prefix": "TYP", "default_uom": make_uom("U").pk}
        )
        assert make_item("A", category=grandchild.pk).code == "ICT-LAP-00001"  # inherited from the parent
        assert make_item("B", category=root.pk).code == "ICT-00001"
        assert make_item("C", category=bare.pk, item_type=typed.pk).code == "TYP-00001"
        assert make_item("D", category=bare.pk).code == "ITM-00001"

    def test_a_typed_sku_is_used_and_the_generator_skips_it(self, actor, org, make_item):
        assert make_item("Typed", sku="ele-00001").code == "ELE-00001"
        assert make_item("Next").code == "ELE-00002"

    def test_a_repeated_typed_sku_is_409(self, make_item):
        make_item("A", sku="X-1")
        with pytest.raises(ConflictError) as error:
            make_item("B", sku="X-1")
        assert error.value.code == "duplicate_code"

    def test_manual_mode_asks_for_the_sku(self, actor, org, make_item):
        settings_services.change_setting(actor, org, "masterdata.sku_mode", "ORGANIZATION", "MANUAL")
        with pytest.raises(ValidationFailed) as error:
            make_item("No sku")
        assert code_of(error.value) == "required"
        assert make_item("With sku", sku="MAN-1").code == "MAN-1"

    def test_a_rolled_back_item_gives_its_number_back(self, actor, org, make_item):
        with pytest.raises(ValidationFailed), transaction.atomic():
            make_item(
                "Bad", purchase_uom=md.create_uom(actor, org, {"code": "Z", "name_en": "Z", "uom_class": "WEIGHT"}).pk
            )
        assert make_item("Good").code == "ELE-00001"
        assert SkuCounter.objects.get(organization=org, prefix="ELE").next_value == 2

    def test_the_sku_never_changes(self, actor, make_item):
        item = make_item()
        md.update_item(actor, item, {"sku": "OTHER", "name_en": "Renamed"})
        item.refresh_from_db()
        assert (item.code, item.name_en) == ("ELE-00001", "Renamed")

    def test_the_prefix_is_validated(self, actor, org):
        with pytest.raises(ValidationFailed):
            md.create_category(actor, org, {"code": "X", "name_en": "X", "sku_prefix": "bad prefix!"})


@pytest.mark.django_db(transaction=True)
def test_twenty_concurrent_creations_get_twenty_different_consecutive_skus(two_orgs, actor, org):
    category = md.create_category(actor, org, {"code": "ELECTRICAL", "name_en": "Electrical", "sku_prefix": "ELE"})
    unit = md.create_uom(actor, org, {"code": "EACH", "name_en": "Each", "uom_class": "COUNT"})
    item_type = md.create_item_type(actor, org, {"code": "T", "name_en": "T", "default_uom": unit.pk})
    barrier, made, errors = threading.Barrier(20), [], []
    lock = threading.Lock()

    def work(n: int) -> None:
        try:
            barrier.wait(timeout=30)
            item = md.create_item(
                actor, org, {"name_en": f"Item {n}", "category": category.pk, "item_type": item_type.pk}
            )
            with lock:
                made.append(item.code)
        except BaseException as exc:  # reported in the main thread
            with lock:
                errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=work, args=(n,)) for n in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert not errors, errors
    assert sorted(made) == [f"ELE-{n:05d}" for n in range(1, 21)]


# ---------------------------------------------------------------- fields and defaults
class TestCreate:
    def test_defaults_come_from_the_item_type(self, actor, org, category, make_uom):
        unit = make_uom("KG", "WEIGHT")
        kind = md.create_item_type(
            actor, org,
            {"code": "ASSET", "name_en": "Asset", "default_uom": unit.pk, "default_tracking_mode": "SERIALIZED", "is_returnable_default": True},  # noqa: E501
        )  # fmt: skip
        item = md.create_item(actor, org, {"name_en": "Laptop", "category": category.pk, "item_type": kind.pk})
        assert (item.tracking_mode, item.is_returnable, item.base_uom_id) == ("SERIALIZED", True, unit.pk)
        assert item.purchase_uom_id == item.issue_uom_id == unit.pk
        assert (item.has_movements, item.is_active) == (False, True)

    def test_everything_can_be_given(self, actor, org, category, item_type, make_uom):
        box, pcs = make_uom("BOX"), make_uom("PCS")
        md.create_conversion(actor, org, {"from_uom": box.pk, "to_uom": pcs.pk, "factor": Decimal("12")})
        brand = md.create_brand(actor, org, {"code": "ACME", "name_en": "Acme"})
        maker = md.create_manufacturer(actor, org, {"code": "MAKER", "name_en": "Maker"})
        item = md.create_item(
            actor, org,
            {"name_en": "Pen", "name_bn": "কলম", "description": "Blue", "category": category.pk, "item_type": item_type.pk,  # noqa: E501
             "brand": brand.pk, "manufacturer": maker.pk, "base_uom": pcs.pk, "purchase_uom": box.pk, "issue_uom": pcs.pk,  # noqa: E501
             "tracking_mode": "LOT", "is_returnable": False, "shelf_life_days": 365, "standard_cost": Decimal("12.5"),
             "legacy_code": "PL-77", "hs_code": "9608.10"},
        )  # fmt: skip
        item.refresh_from_db()
        assert (item.name_bn, item.tracking_mode, item.shelf_life_days, item.legacy_code) == (
            "কলম",
            "LOT",
            365,
            "PL-77",
        )
        assert item.standard_cost == Decimal("12.500000") and item.purchase_uom_id == box.pk

    def test_a_name_category_and_type_are_required(self, actor, org, category, item_type):
        for body in ({"name_en": " ", "category": category.pk, "item_type": item_type.pk},
                     {"name_en": "X", "item_type": item_type.pk}, {"name_en": "X", "category": category.pk}):  # fmt: skip  # noqa: E501
            with pytest.raises(ValidationFailed):
                md.create_item(actor, org, body)

    def test_a_type_without_a_default_unit_needs_a_base_unit(self, actor, org, category):
        bare = md.create_item_type(actor, org, {"code": "BARE", "name_en": "Bare"})
        with pytest.raises(ValidationFailed) as error:
            md.create_item(actor, org, {"name_en": "X", "category": category.pk, "item_type": bare.pk})
        assert error.value.details[0]["field"] == "base_uom"

    def test_a_deactivated_category_is_rejected_for_a_new_item(self, actor, make_item, category):
        md.set_category_active(actor, category, False)
        with pytest.raises(ValidationFailed) as error:
            make_item("New")
        assert code_of(error.value) == "inactive" and error.value.details[0]["field"] == "category"

    def test_other_references_must_be_active_and_own(self, two_orgs, actor, make_item):
        foreign = md.create_brand(two_orgs.b.user, two_orgs.b.organization, {"code": "B", "name_en": "B"})
        with pytest.raises(ValidationFailed) as error:
            make_item("X", brand=foreign.pk)
        assert code_of(error.value) == "not_found"

    def test_an_existing_item_keeps_working_after_its_category_was_deactivated(self, actor, make_item, category):
        item = make_item()
        md.set_category_active(actor, category, False)
        md.update_item(actor, item, {"name_en": "Still editable", "category": category.pk})
        item.refresh_from_db()
        assert item.name_en == "Still editable"

    def test_deactivate_and_reactivate(self, actor, make_item):
        item = make_item()
        md.set_item_active(actor, item, False)
        item.refresh_from_db()
        assert (item.is_active, item.deactivated_by_id) == (False, actor.pk)
        md.set_item_active(actor, item, True)
        item.refresh_from_db()
        assert item.is_active and item.deactivated_at is None

    def test_a_narrow_role_cannot_write(self, two_orgs, org, make_item):
        from core.organizations.services import create_org_unit

        unit = create_org_unit(None, org, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
        narrow = two_orgs.new_user()
        grant(narrow, org, ["masterdata.item.create", "masterdata.item.edit"], "ORG_UNIT", default_org_unit=unit.pk)
        item = make_item()
        with pytest.raises(PermissionDeniedError):
            md.update_item(narrow, item, {"name_en": "X"})
        with pytest.raises(PermissionDeniedError):
            md.create_item(narrow, org, {"name_en": "X"})

    def test_the_database_refuses_a_zero_shelf_life_and_a_negative_cost(self, make_item):
        item = make_item()
        for field, value in (("shelf_life_days", 0), ("standard_cost", Decimal("-1"))):
            with pytest.raises(IntegrityError), transaction.atomic():
                Item.objects.filter(pk=item.pk).update(**{field: value})


# ---------------------------------------------------------------- legacy code
class TestLegacyCode:
    def test_unique_per_organization_when_set(self, two_orgs, org, make_item):
        make_item("A", legacy_code="PL-1")
        with pytest.raises(ConflictError) as error:
            make_item("B", legacy_code="PL-1")
        assert error.value.code == "duplicate_legacy_code"
        # items without one never clash, and another organization may use the same code
        make_item("C"), make_item("D", legacy_code=""), make_item("E", legacy_code=None)
        assert Item.objects.filter(organization=org, legacy_code__isnull=True).count() == 3

    def test_the_same_code_is_free_in_another_organization(self, two_orgs, make_item):
        make_item("A", legacy_code="PL-1")
        unit = md.create_uom(
            two_orgs.b.user, two_orgs.b.organization, {"code": "U", "name_en": "U", "uom_class": "COUNT"}
        )
        cat = md.create_category(two_orgs.b.user, two_orgs.b.organization, {"code": "C", "name_en": "C"})
        kind = md.create_item_type(
            two_orgs.b.user, two_orgs.b.organization, {"code": "T", "name_en": "T", "default_uom": unit.pk}
        )
        other = md.create_item(
            two_orgs.b.user, two_orgs.b.organization,
            {"name_en": "Other", "category": cat.pk, "item_type": kind.pk, "legacy_code": "PL-1"},
        )  # fmt: skip
        assert other.legacy_code == "PL-1"

    def test_changing_to_a_taken_code_is_409_and_keeping_your_own_is_fine(self, actor, make_item):
        make_item("A", legacy_code="PL-1")
        mine = make_item("B", legacy_code="PL-2")
        md.update_item(actor, mine, {"legacy_code": "PL-2", "name_en": "B2"})
        with pytest.raises(ConflictError):
            md.update_item(actor, mine, {"legacy_code": "PL-1"})
        md.update_item(actor, mine, {"legacy_code": ""})
        mine.refresh_from_db()
        assert mine.legacy_code is None


# ---------------------------------------------------------------- units
class TestUnits:
    def test_a_purchase_unit_needs_a_conversion_to_the_base_unit(self, actor, org, make_uom, make_item):
        pcs, box = make_uom("PCS"), make_uom("BOX")
        with pytest.raises(ValidationFailed) as error:
            make_item("Pen", base_uom=pcs.pk, purchase_uom=box.pk)
        assert code_of(error.value) == "no_conversion" and error.value.details[0]["field"] == "purchase_uom"
        md.create_conversion(actor, org, {"from_uom": box.pk, "to_uom": pcs.pk, "factor": 12})
        assert make_item("Pen", base_uom=pcs.pk, purchase_uom=box.pk).purchase_uom_id == box.pk

    def test_a_rule_of_the_item_allows_a_unit_of_another_class(self, actor, org, make_uom, make_item):
        metre, roll = make_uom("M", "LENGTH", decimals_allowed=True), make_uom("ROLL")
        cable = make_item("Cable", base_uom=metre.pk)
        with pytest.raises(ValidationFailed):
            md.update_item(actor, cable, {"purchase_uom": roll.pk})
        md.create_conversion(actor, org, {"from_uom": roll.pk, "to_uom": metre.pk, "factor": 90, "item": cable.pk})
        md.update_item(actor, cable, {"purchase_uom": roll.pk})
        cable.refresh_from_db()
        assert cable.purchase_uom_id == roll.pk
        assert md.convert(2, roll, metre, item=cable) == Decimal("180.000000")


# ---------------------------------------------------------------- the lock after movements
class TestLockAfterMovements:
    def test_before_movements_tracking_and_base_unit_can_change(self, actor, make_uom, make_item):
        item = make_item()
        other = make_uom("KG", "WEIGHT")
        md.update_item(
            actor,
            item,
            {"tracking_mode": "SERIALIZED", "base_uom": other.pk, "purchase_uom": other.pk, "issue_uom": other.pk},
        )
        item.refresh_from_db()
        assert (item.tracking_mode, item.base_uom_id) == ("SERIALIZED", other.pk)

    def test_after_movements_changing_tracking_is_422_and_nothing_changes(self, actor, make_item):
        item = make_item()
        Item.objects.filter(pk=item.pk).update(has_movements=True)  # set directly; posting sets it too
        with pytest.raises(UnprocessableError) as error:
            md.update_item(actor, item, {"tracking_mode": "SERIALIZED", "name_en": "Changed too"})
        assert error.value.status_code == 422 and error.value.code == "locked_after_movements"
        item.refresh_from_db()
        assert (item.tracking_mode, item.name_en) == ("BULK", "Laptop")

    def test_after_movements_changing_the_base_unit_is_422(self, actor, make_uom, make_item):
        item = make_item()
        Item.objects.filter(pk=item.pk).update(has_movements=True)
        with pytest.raises(UnprocessableError):
            md.update_item(actor, item, {"base_uom": make_uom("KG", "WEIGHT").pk})

    def test_after_movements_the_other_fields_and_the_same_values_are_fine(self, actor, make_item):
        item = make_item()
        Item.objects.filter(pk=item.pk).update(has_movements=True)
        md.update_item(actor, item, {"name_en": "Renamed", "tracking_mode": "BULK", "base_uom": item.base_uom_id})
        item.refresh_from_db()
        assert item.name_en == "Renamed"

    def test_the_database_refuses_it_too(self, make_uom, make_item):
        item = make_item()
        other = make_uom("KG", "WEIGHT")
        with connection.cursor() as cursor:
            cursor.execute("UPDATE masterdata_item SET has_movements = true WHERE id = %s", [item.pk])
            for sql, args in (
                ("UPDATE masterdata_item SET tracking_mode = 'SERIALIZED' WHERE id = %s", [item.pk]),
                ("UPDATE masterdata_item SET base_uom_id = %s WHERE id = %s", [other.pk, item.pk]),
                ("UPDATE masterdata_item SET has_movements = false WHERE id = %s", [item.pk]),
            ):
                with pytest.raises(IntegrityError, match="cannot change once it has movements"), transaction.atomic():
                    cursor.execute(sql, args)
            cursor.execute(
                "UPDATE masterdata_item SET name_en = 'Fine' WHERE id = %s", [item.pk]
            )  # other columns are free

    def test_before_movements_the_database_allows_the_change(self, make_item):
        item = make_item()
        with connection.cursor() as cursor:
            cursor.execute("UPDATE masterdata_item SET tracking_mode = 'LOT' WHERE id = %s", [item.pk])


# ---------------------------------------------------------------- audit
def test_creating_and_changing_an_item_is_audited(actor, make_item):
    item = make_item()
    md.update_item(actor, item, {"name_bn": "ল্যাপটপ"})
    md.set_item_active(actor, item, False)
    actions = list(AuditLog.objects.filter(object_id=item.pk).order_by("at").values_list("action", flat=True))
    assert actions == ["masterdata.item.created", "masterdata.item.updated", "masterdata.item.deactivated"]
    updated = AuditLog.objects.get(action="masterdata.item.updated")
    assert updated.changes["after"]["name_bn"] == "ল্যাপটপ" and updated.changes["before"]["name_bn"] == ""
