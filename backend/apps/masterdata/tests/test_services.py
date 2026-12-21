"""Services of 3.1: conversion arithmetic, rules for conversions, the category tree, references, audit."""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.masterdata import services as md
from apps.masterdata.models import UOM, Category, UOMConversion
from core.audit.models import AuditLog
from core.common.exceptions import ConflictError, PermissionDeniedError, ValidationFailed
from core.organizations.tests.fixtures import grant

pytestmark = pytest.mark.django_db


def rule(actor, org, source: UOM, target: UOM, factor: str, **extra) -> UOMConversion:
    return md.create_conversion(
        actor, org, {"from_uom": source.pk, "to_uom": target.pk, "factor": Decimal(factor), **extra}
    )


def code_of(error: ValidationFailed) -> str:
    return str(error.details[0]["code"])


# ---------------------------------------------------------------- convert
class TestConvert:
    @pytest.fixture
    def units(self, actor, org, make_uom):
        pcs, box = make_uom("PCS"), make_uom("BOX")
        kg, g = make_uom("KG", "WEIGHT", decimals_allowed=True), make_uom("G", "WEIGHT", decimals_allowed=True)
        rule(actor, org, box, pcs, "12")
        rule(actor, org, kg, g, "1000")
        return {"PCS": pcs, "BOX": box, "KG": kg, "G": g}

    def test_box_of_twelve_to_pieces_and_back_is_exact(self, units):
        assert md.convert(Decimal("3"), units["BOX"], units["PCS"]) == Decimal("36.000000")
        assert md.convert(Decimal("36"), units["PCS"], units["BOX"]) == Decimal("3.000000")

    def test_kilograms_to_grams_and_back(self, units):
        assert md.convert(Decimal("2.5"), units["KG"], units["G"]) == Decimal("2500.000000")
        assert md.convert(Decimal("2500"), units["G"], units["KG"]) == Decimal("2.500000")

    def test_the_result_rounds_half_up_at_six_places(self, units):
        # 1 PCS = 1/12 BOX = 0.083333... ; 5 PCS = 0.416666...67
        assert md.convert(Decimal("5"), units["PCS"], units["BOX"]) == Decimal("0.416667")
        assert md.convert(Decimal("0.0000005"), units["G"], units["G"]) == Decimal("0.000001")  # half up

    def test_the_same_unit_is_the_quantity_itself(self, units):
        assert md.convert(7, units["PCS"], units["PCS"]) == Decimal("7.000000")

    def test_integers_and_strings_are_accepted_floats_are_not(self, units):
        assert md.convert("2", units["BOX"], units["PCS"]) == Decimal("24.000000")
        with pytest.raises(TypeError):
            md.convert(1.5, units["BOX"], units["PCS"])  # type: ignore[arg-type]

    def test_across_classes_without_an_item_rule_is_400(self, units):
        with pytest.raises(ValidationFailed) as error:
            md.convert(Decimal("1"), units["KG"], units["PCS"])
        assert code_of(error.value) == "no_conversion"

    def test_two_units_with_no_rule_is_400(self, actor, org, make_uom, units):
        dozen = make_uom("DOZEN")
        with pytest.raises(ValidationFailed) as error:
            md.convert(Decimal("1"), dozen, units["PCS"])
        assert code_of(error.value) == "no_conversion"

    def test_rules_do_not_chain(self, actor, org, make_uom, units):
        # BOX -> PCS and PCS -> DOZEN exist, BOX -> DOZEN does not
        dozen = make_uom("DOZEN")
        rule(actor, org, dozen, units["PCS"], "12")
        with pytest.raises(ValidationFailed):
            md.convert(Decimal("1"), units["BOX"], dozen)

    def test_a_rule_for_one_item_wins_and_is_the_only_way_across_classes(self, org, actor, units, make_item):
        item = make_item("Cable roll")
        other = make_item("Other")
        for factor, target in (("30", "KG"), ("10", "PCS")):
            rule(actor, org, units["BOX"], units[target], factor, item=item.pk)
        assert md.convert(Decimal("2"), units["BOX"], units["KG"], item=item) == Decimal("60.000000")
        assert md.convert(Decimal("2"), units["BOX"], units["PCS"], item=item) == Decimal("20.000000")  # not 24
        assert md.convert(Decimal("2"), units["BOX"], units["PCS"]) == Decimal("24.000000")  # generic for the rest
        assert md.convert(Decimal("2"), units["BOX"], units["PCS"], item=other) == Decimal("24.000000")
        with pytest.raises(ValidationFailed):
            md.convert(Decimal("2"), units["BOX"], units["KG"])  # the rule belongs to that item only
        with pytest.raises(ValidationFailed):
            md.convert(Decimal("2"), units["BOX"], units["KG"], item=other)

    def test_a_deactivated_rule_is_not_used(self, actor, org, units):
        generic = UOMConversion.objects.get(from_uom=units["BOX"])
        md.set_conversion_active(actor, generic, False)
        with pytest.raises(ValidationFailed):
            md.convert(Decimal("1"), units["BOX"], units["PCS"])

    def test_units_of_another_organization_are_not_found(self, two_orgs, units):
        other = md.create_uom(
            two_orgs.b.user, two_orgs.b.organization, {"code": "PCS", "name_en": "P", "uom_class": "COUNT"}
        )
        with pytest.raises(ValidationFailed) as error:
            md.convert(Decimal("1"), units["PCS"], other)
        assert code_of(error.value) == "not_found"


# ---------------------------------------------------------------- units and conversions
class TestUnitsAndRules:
    def test_a_code_is_normalised_and_unique_per_organization(self, two_orgs, actor, org, make_uom):
        unit = make_uom("pcs")
        assert unit.code == "PCS"
        with pytest.raises(ConflictError) as error:
            make_uom("PCS")
        assert error.value.code == "duplicate_code"
        other = md.create_uom(
            two_orgs.b.user, two_orgs.b.organization, {"code": "PCS", "name_en": "P", "uom_class": "COUNT"}
        )
        assert other.organization_id == two_orgs.b.organization.pk  # the same code is fine elsewhere

    @pytest.mark.parametrize("code", ["", "has space", "-lead", "A" * 41, "ü"])
    def test_a_bad_code_is_400(self, make_uom, code):
        with pytest.raises(ValidationFailed):
            make_uom(code)

    def test_a_name_is_required(self, actor, org):
        with pytest.raises(ValidationFailed):
            md.create_uom(actor, org, {"code": "X", "name_en": "  ", "uom_class": "COUNT"})

    def test_the_code_and_class_do_not_change(self, actor, make_uom):
        unit = make_uom("KG", "WEIGHT")
        md.update_uom(actor, unit, {"code": "ZZ", "uom_class": "COUNT", "name_en": "Kilogram", "symbol": "kg"})
        unit.refresh_from_db()
        assert (unit.code, unit.uom_class, unit.name_en, unit.symbol) == ("KG", "WEIGHT", "Kilogram", "kg")

    def test_a_rule_for_all_items_joins_units_of_one_class(self, actor, org, make_uom):
        with pytest.raises(ValidationFailed) as error:
            rule(actor, org, make_uom("KG", "WEIGHT"), make_uom("PCS"), "1")
        assert code_of(error.value) == "cross_class"

    def test_a_factor_must_be_positive_and_the_units_different(self, actor, org, make_uom):
        a, b = make_uom("A"), make_uom("B")
        with pytest.raises(ValidationFailed) as error:
            rule(actor, org, a, b, "0")
        assert code_of(error.value) == "positive"
        with pytest.raises(ValidationFailed) as error:
            rule(actor, org, a, a, "1")
        assert code_of(error.value) == "same_unit"

    def test_the_same_pair_cannot_be_given_twice_in_either_direction(self, actor, org, make_uom):
        a, b = make_uom("A"), make_uom("B")
        rule(actor, org, a, b, "4")
        for pair in ((a, b), (b, a)):
            with pytest.raises(ConflictError) as error:
                rule(actor, org, *pair, "2")
            assert error.value.code == "duplicate_conversion"

    def test_a_removed_rule_comes_back_with_the_new_factor(self, actor, org, make_uom):
        a, b = make_uom("A"), make_uom("B")
        first = rule(actor, org, a, b, "4")
        md.set_conversion_active(actor, first, False)
        again = rule(actor, org, a, b, "5")
        assert again.pk == first.pk and again.is_active and again.factor == Decimal("5")
        assert UOMConversion.objects.count() == 1

    def test_a_deactivated_unit_cannot_start_a_rule(self, actor, org, make_uom):
        a, b = make_uom("A"), make_uom("B")
        md.set_uom_active(actor, b, False)
        with pytest.raises(ValidationFailed) as error:
            rule(actor, org, a, b, "2")
        assert code_of(error.value) == "inactive"

    def test_the_database_refuses_a_zero_factor_and_a_unit_to_itself(self, org, make_uom):
        from django.db import IntegrityError, transaction

        a, b = make_uom("A"), make_uom("B")
        for kwargs in ({"from_uom": a, "to_uom": b, "factor": 0}, {"from_uom": a, "to_uom": a, "factor": 1}):
            with pytest.raises(IntegrityError), transaction.atomic():
                UOMConversion.objects.create(organization=org, **kwargs)

    def test_every_change_is_audited_with_before_and_after(self, actor, make_uom):
        unit = make_uom("KG", "WEIGHT")
        md.update_uom(actor, unit, {"symbol": "kg"})
        md.set_uom_active(actor, unit, False)
        md.set_uom_active(actor, unit, True)
        actions = list(AuditLog.objects.filter(object_id=unit.pk).order_by("at").values_list("action", flat=True))
        assert actions == [
            "masterdata.uom.created", "masterdata.uom.updated", "masterdata.uom.deactivated",
            "masterdata.uom.reactivated",
        ]  # fmt: skip
        updated = AuditLog.objects.get(action="masterdata.uom.updated")
        assert updated.changes == {"before": {"symbol": ""}, "after": {"symbol": "kg"}}


# ---------------------------------------------------------------- categories
class TestCategories:
    def make(self, actor, org, code, parent=None):
        return md.create_category(
            actor, org, {"code": code, "name_en": code.title(), "parent": parent.pk if parent else None}
        )

    def test_the_path_is_the_chain_of_ids_and_the_depth_counts_them(self, actor, org):
        root = self.make(actor, org, "A")
        child = self.make(actor, org, "B", root)
        leaf = self.make(actor, org, "C", child)
        for node in (root, child, leaf):
            node.refresh_from_db()
        assert root.path == f"/{root.pk}/" and root.depth == 1
        assert leaf.path == f"/{root.pk}/{child.pk}/{leaf.pk}/" and leaf.depth == 3

    def test_a_category_moved_under_its_own_descendant_is_400(self, actor, org):
        root = self.make(actor, org, "A")
        child = self.make(actor, org, "B", root)
        leaf = self.make(actor, org, "C", child)
        for target in (leaf, child, root):  # a grandchild, a child, itself
            with pytest.raises(ValidationFailed) as error:
                md.move_category(actor, Category.objects.get(pk=root.pk), target.pk)
            assert code_of(error.value) == "cycle"
        assert Category.objects.get(pk=root.pk).parent_id is None  # nothing moved

    def test_moving_carries_the_whole_subtree(self, actor, org):
        a, b = self.make(actor, org, "A"), self.make(actor, org, "B")
        child = self.make(actor, org, "C", a)
        leaf = self.make(actor, org, "D", child)
        md.move_category(actor, Category.objects.get(pk=child.pk), b.pk)
        child.refresh_from_db(), leaf.refresh_from_db()
        assert child.parent_id == b.pk
        assert child.path == f"/{b.pk}/{child.pk}/" and leaf.path == f"/{b.pk}/{child.pk}/{leaf.pk}/"
        md.move_category(actor, Category.objects.get(pk=child.pk), None)
        leaf.refresh_from_db()
        assert leaf.path == f"/{child.pk}/{leaf.pk}/"

    def test_the_depth_limit_is_a_setting(self, actor, org):
        from core.settings_registry import services as settings_services

        settings_services.change_setting(actor, org, "masterdata.category_max_depth", "ORGANIZATION", 2)
        top = self.make(actor, org, "A")
        mid = self.make(actor, org, "B", top)
        with pytest.raises(ValidationFailed) as error:
            self.make(actor, org, "C", mid)
        assert code_of(error.value) == "too_deep"
        other_top = self.make(actor, org, "X")
        with pytest.raises(ValidationFailed):  # moving a subtree must count its own height
            md.move_category(actor, Category.objects.get(pk=other_top.pk), mid.pk)

    def test_a_deactivated_category_cannot_be_a_parent_or_a_default(self, actor, org):
        root = self.make(actor, org, "A")
        md.set_category_active(actor, root, False)
        with pytest.raises(ValidationFailed) as error:
            self.make(actor, org, "B", root)
        assert code_of(error.value) == "inactive"
        with pytest.raises(ValidationFailed) as error:
            md.create_item_type(actor, org, {"code": "T", "name_en": "T", "default_category": root.pk})
        assert code_of(error.value) == "inactive"

    def test_a_category_with_active_children_cannot_be_deactivated(self, actor, org):
        root = self.make(actor, org, "A")
        child = self.make(actor, org, "B", root)
        with pytest.raises(ConflictError) as error:
            md.set_category_active(actor, root, False)
        assert error.value.code == "has_active_children"
        md.set_category_active(actor, child, False)
        md.set_category_active(actor, root, False)
        with pytest.raises(ConflictError) as error:  # and a child cannot come back under a dead parent
            md.set_category_active(actor, child, True)
        assert error.value.code == "parent_inactive"

    def test_a_parent_of_another_organization_is_not_found(self, two_orgs, actor, org):
        foreign = md.create_category(two_orgs.b.user, two_orgs.b.organization, {"code": "A", "name_en": "A"})
        with pytest.raises(ValidationFailed) as error:
            self.make(actor, org, "B", foreign)
        assert code_of(error.value) == "not_found"


# ---------------------------------------------------------------- types, brands, manufacturers
class TestItemTypesAndPartners:
    def test_a_type_keeps_working_after_its_unit_was_deactivated_but_cannot_be_pointed_at_one(
        self, actor, org, make_uom
    ):
        pcs, box = make_uom("PCS"), make_uom("BOX")
        item_type = md.create_item_type(actor, org, {"code": "CONS", "name_en": "Consumable", "default_uom": pcs.pk})
        md.set_uom_active(actor, pcs, False)
        md.update_item_type(actor, item_type, {"name_bn": "ভোগ্য", "default_uom": pcs.pk})  # unchanged: allowed
        md.set_uom_active(actor, box, False)
        with pytest.raises(ValidationFailed) as error:
            md.update_item_type(actor, item_type, {"default_uom": box.pk})
        assert code_of(error.value) == "inactive"

    def test_defaults(self, actor, org):
        item_type = md.create_item_type(actor, org, {"code": "T", "name_en": "T"})
        assert (item_type.default_tracking_mode, item_type.is_returnable_default) == ("BULK", False)

    @pytest.mark.parametrize("kind", ["brand", "manufacturer"])
    def test_brands_and_manufacturers(self, actor, org, kind):
        create, update = getattr(md, f"create_{kind}"), getattr(md, f"update_{kind}")
        active = getattr(md, f"set_{kind}_active")
        row = create(actor, org, {"code": "acme", "name_en": "Acme", "country": "BD"})
        update(actor, row, {"country": "IN"})
        active(actor, row, False)
        row.refresh_from_db()
        assert (row.code, row.country, row.is_active, row.deactivated_by_id) == ("ACME", "IN", False, actor.pk)
        with pytest.raises(ConflictError):
            create(actor, org, {"code": "ACME", "name_en": "Again"})
        active(actor, row, True)
        row.refresh_from_db()
        assert row.is_active and row.deactivated_at is None


# ---------------------------------------------------------------- who may write
class TestAuthority:
    def test_changing_master_data_needs_an_organization_wide_role(self, two_orgs, org, make_uom):
        from core.organizations.services import create_org_unit

        unit = create_org_unit(None, org, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
        narrow = two_orgs.new_user()
        grant(
            narrow, org, ["masterdata.uom.manage", "masterdata.category.manage"], "ORG_UNIT", default_org_unit=unit.pk
        )
        with pytest.raises(PermissionDeniedError) as error:
            md.create_uom(narrow, org, {"code": "X", "name_en": "X", "uom_class": "COUNT"})
        assert error.value.code == "scope_too_narrow"
        with pytest.raises(PermissionDeniedError):
            md.create_category(narrow, org, {"code": "X", "name_en": "X"})
        assert not UOM.objects.filter(code="X").exists()
        assert make_uom("OK")  # the organization-wide administrator still can
