"""Custom fields (3.2): definitions, the value of each data type, required and unique, applicability by item type."""

from __future__ import annotations

import threading

import pytest
from django.db import IntegrityError, connection, transaction

from apps.masterdata import services as md
from apps.masterdata.models import CustomFieldDefinition, CustomFieldValue
from core.audit.models import AuditLog
from core.common.exceptions import ConflictError, ValidationFailed

pytestmark = pytest.mark.django_db


def define(actor, org, code="ram", data_type="TEXT", **extra) -> CustomFieldDefinition:
    body = {"entity": "ITEM", "code": code, "label_en": code.upper(), "data_type": data_type, **extra}
    return md.create_custom_field(actor, org, body)


def problems(error: ValidationFailed) -> dict[str, str]:
    return {str(d["field"]): str(d["code"]) for d in error.details}


CHOICES = [
    {"value": "red", "label_en": "Red", "label_bn": "লাল"},
    {"value": "blue", "label_en": "Blue", "label_bn": "নীল"},
]


# ---------------------------------------------------------------- definitions
class TestDefinitions:
    def test_every_data_type_can_be_defined(self, actor, org, make_item):
        item = make_item()
        define(actor, org, "text_f"), define(actor, org, "num", "NUMBER"), define(actor, org, "day", "DATE")
        define(actor, org, "flag", "BOOL"), define(actor, org, "colour", "CHOICE", choices=CHOICES)
        define(actor, org, "colours", "MULTI", choices=CHOICES), define(actor, org, "see", "REF", ref_entity="ITEM")
        assert CustomFieldDefinition.objects.filter(organization=org).count() == 7
        assert item  # the fixture chain works with definitions present

    @pytest.mark.parametrize("code", ["Has Caps", "1abc", "", "a" * 41, "with-dash"])
    def test_a_bad_code_is_400(self, actor, org, code):
        with pytest.raises(ValidationFailed):
            define(actor, org, code)

    def test_the_code_is_unique_per_entity_and_organization(self, two_orgs, actor, org):
        define(actor, org, "ram")
        with pytest.raises(ConflictError) as error:
            define(actor, org, "ram")
        assert error.value.code == "duplicate_code"
        define(two_orgs.b.user, two_orgs.b.organization, "ram")
        md.create_custom_field(
            actor, org, {"entity": "SUPPLIER", "code": "ram", "label_en": "RAM", "data_type": "TEXT"}
        )

    def test_a_list_field_needs_valid_choices_and_others_none(self, actor, org):
        for bad in (
            None,
            [],
            [{"value": "a"}],
            [{"value": "a", "label_en": "A"}, {"value": "a", "label_en": "B"}],
            "x",
        ):
            with pytest.raises(ValidationFailed):
                define(actor, org, "pick", "CHOICE", choices=bad)
        with pytest.raises(ValidationFailed):
            define(actor, org, "text_f", "TEXT", choices=CHOICES)

    def test_a_reference_field_names_its_target_and_others_do_not(self, actor, org):
        with pytest.raises(ValidationFailed):
            define(actor, org, "see", "REF")
        with pytest.raises(ValidationFailed):
            define(actor, org, "txt", "TEXT", ref_entity="ITEM")

    def test_only_an_item_field_may_belong_to_an_item_type(self, actor, org, item_type):
        define(actor, org, "ok", item_type=item_type.pk)
        with pytest.raises(ValidationFailed):
            md.create_custom_field(
                actor, org,
                {"entity": "SUPPLIER", "code": "no", "label_en": "No", "data_type": "TEXT", "item_type": item_type.pk},
            )  # fmt: skip

    def test_a_boolean_or_multi_field_cannot_be_unique(self, actor, org):
        with pytest.raises(ValidationFailed):
            define(actor, org, "flag", "BOOL", is_unique=True)

    def test_the_kind_of_a_field_never_changes(self, actor, org):
        field = define(actor, org, "ram")
        md.update_custom_field(
            actor, field, {"data_type": "NUMBER", "code": "x", "entity": "SUPPLIER", "label_en": "Memory"}
        )
        field.refresh_from_db()
        assert (field.data_type, field.code, field.entity, field.label_en) == ("TEXT", "ram", "ITEM", "Memory")

    def test_definitions_are_audited(self, actor, org):
        field = define(actor, org, "ram")
        md.update_custom_field(actor, field, {"is_required": True})
        md.set_custom_field_active(actor, field, False)
        actions = list(AuditLog.objects.filter(object_id=field.pk).order_by("at").values_list("action", flat=True))
        assert actions == [
            "masterdata.custom_field.created", "masterdata.custom_field.updated", "masterdata.custom_field.deactivated",
        ]  # fmt: skip


# ---------------------------------------------------------------- values
class TestValues:
    def test_a_missing_required_field_is_400_with_the_field_path(self, actor, org, make_item):
        define(actor, org, "ram", is_required=True)
        with pytest.raises(ValidationFailed) as error:
            make_item("Laptop")
        assert error.value.status_code == 400
        assert problems(error.value) == {"custom_fields.ram": "required"}

    def test_a_required_field_that_is_given_is_stored_and_read_back(self, actor, org, make_item):
        define(actor, org, "ram", is_required=True)
        item = make_item("Laptop", custom_fields={"ram": " 16 GB "})
        row = CustomFieldValue.objects.get(entity_id=item.pk)
        assert (row.value, row.value_text, row.organization_id) == ("16 GB", "16 GB", org.pk)

    def test_all_problems_are_reported_together(self, actor, org, make_item):
        define(actor, org, "ram", is_required=True), define(actor, org, "weight", "NUMBER")
        with pytest.raises(ValidationFailed) as error:
            make_item("Laptop", custom_fields={"weight": "heavy", "nope": "x"})
        assert problems(error.value) == {
            "custom_fields.weight": "invalid_number", "custom_fields.nope": "unknown_field", "custom_fields.ram": "required",  # noqa: E501
        }  # fmt: skip

    def test_nothing_is_saved_when_a_field_is_wrong(self, actor, org, make_item):
        from apps.masterdata.models import Item

        define(actor, org, "ram", is_required=True)
        with pytest.raises(ValidationFailed), transaction.atomic():
            make_item("Laptop")
        assert not Item.objects.exists() and not CustomFieldValue.objects.exists()

    @pytest.mark.parametrize(
        ("data_type", "extra", "good", "stored", "bad"),
        [
            ("TEXT", {}, "hello", "hello", [5, True, "x" * 2001]),
            ("NUMBER", {}, "12.50", "12.5", ["abc", True, "NaN", "Infinity", [1]]),
            ("NUMBER", {}, 7, "7", []),
            ("NUMBER", {}, 0.5, "0.5", []),
            ("DATE", {}, "2026-12-18", "2026-12-18", ["18/12/2026", "2026-13-01", 20261218]),
            ("BOOL", {}, True, True, ["yes", 1, "true"]),
            ("CHOICE", {"choices": CHOICES}, "red", "red", ["green", ["red"], 1]),
            (
                "MULTI",
                {"choices": CHOICES},
                ["blue", "red"],
                ["red", "blue"],
                ["red", ["red", "red"], ["green"], "red"],
            ),
        ],
    )
    def test_each_data_type(self, actor, org, make_item, data_type, extra, good, stored, bad):
        define(actor, org, "f", data_type, **extra)
        item = make_item("Thing", custom_fields={"f": good})
        assert CustomFieldValue.objects.get(entity_id=item.pk).value == stored
        for value in bad:
            with pytest.raises(ValidationFailed) as error:
                md.update_item(actor, item, {"custom_fields": {"f": value}})
            assert list(problems(error.value)) == ["custom_fields.f"], value
        assert CustomFieldValue.objects.get(entity_id=item.pk).value == stored  # a bad value changed nothing

    def test_a_choice_is_searchable_by_its_labels(self, actor, org, make_item):
        define(actor, org, "colour", "CHOICE", choices=CHOICES)
        item = make_item("Thing", custom_fields={"colour": "red"})
        text = CustomFieldValue.objects.get(entity_id=item.pk).value_text
        assert {"red", "Red", "লাল"} <= set(text.split())

    def test_a_reference_must_exist_in_this_organization_and_be_active(self, two_orgs, actor, org, make_item, category):
        define(actor, org, "see", "REF", ref_entity="CATEGORY")
        item = make_item("Thing", custom_fields={"see": str(category.pk)})
        assert CustomFieldValue.objects.get(entity_id=item.pk).value == str(category.pk)
        foreign = md.create_category(two_orgs.b.user, two_orgs.b.organization, {"code": "X", "name_en": "X"})
        for value in (str(foreign.pk), "not-a-uuid", "11111111-1111-1111-1111-111111111111"):
            with pytest.raises(ValidationFailed):
                md.update_item(actor, item, {"custom_fields": {"see": value}})
        md.set_category_active(actor, category, False)
        with pytest.raises(ValidationFailed):  # even your own, once it is deactivated
            md.update_item(actor, item, {"custom_fields": {"see": str(category.pk)}})

    def test_an_empty_value_clears_an_optional_field_but_not_a_required_one(self, actor, org, make_item):
        define(actor, org, "note"), define(actor, org, "ram", is_required=True)
        item = make_item("Thing", custom_fields={"note": "x", "ram": "8"})
        md.update_item(actor, item, {"custom_fields": {"note": ""}})
        assert CustomFieldValue.objects.filter(entity_id=item.pk).count() == 1
        with pytest.raises(ValidationFailed) as error:
            md.update_item(actor, item, {"custom_fields": {"ram": None}})
        assert problems(error.value) == {"custom_fields.ram": "required"}

    def test_an_update_without_custom_fields_keeps_the_values(self, actor, org, make_item):
        define(actor, org, "ram")
        item = make_item("Thing", custom_fields={"ram": "8"})
        md.update_item(actor, item, {"name_en": "Renamed"})
        assert CustomFieldValue.objects.get(entity_id=item.pk).value == "8"

    def test_a_field_of_one_item_type_applies_to_that_type_only(self, actor, org, make_uom, make_item, item_type):
        other = md.create_item_type(
            actor, org, {"code": "ASSET", "name_en": "Asset", "default_uom": item_type.default_uom_id}
        )
        define(actor, org, "serial_note", item_type=other.pk, is_required=True)
        make_item("Plain consumable")  # not required here
        with pytest.raises(ValidationFailed) as error:
            make_item("An asset", item_type=other.pk)
        assert problems(error.value) == {"custom_fields.serial_note": "required"}
        with pytest.raises(ValidationFailed) as error:
            make_item("Plain 2", custom_fields={"serial_note": "x"})
        assert problems(error.value) == {"custom_fields.serial_note": "unknown_field"}
        assert make_item("An asset", item_type=other.pk, custom_fields={"serial_note": "s"})

    def test_changing_the_type_applies_the_new_types_required_fields(self, actor, org, make_item, item_type):
        other = md.create_item_type(
            actor, org, {"code": "ASSET", "name_en": "Asset", "default_uom": item_type.default_uom_id}
        )
        define(actor, org, "serial_note", item_type=other.pk, is_required=True)
        item = make_item("Thing")
        with pytest.raises(ValidationFailed) as error:
            md.update_item(actor, item, {"item_type": other.pk})
        assert problems(error.value) == {"custom_fields.serial_note": "required"}
        md.update_item(actor, item, {"item_type": other.pk, "custom_fields": {"serial_note": "ok"}})

    def test_a_deactivated_field_is_no_longer_required_or_accepted_but_keeps_its_values(self, actor, org, make_item):
        field = define(actor, org, "ram", is_required=False)
        item = make_item("Thing", custom_fields={"ram": "8"})
        md.update_custom_field(actor, field, {"is_required": True})
        md.set_custom_field_active(actor, field, False)
        make_item("Another")  # not required any more
        with pytest.raises(ValidationFailed):
            md.update_item(actor, item, {"custom_fields": {"ram": "16"}})
        assert CustomFieldValue.objects.filter(definition=field).count() == 1  # kept

    def test_values_are_audited_with_the_item(self, actor, org, make_item):
        define(actor, org, "ram")
        item = make_item("Thing", custom_fields={"ram": "8"})
        md.update_item(actor, item, {"custom_fields": {"ram": "16"}})
        updated = AuditLog.objects.get(action="masterdata.item.updated")
        assert (updated.changes["before"]["custom_fields"], updated.changes["after"]["custom_fields"]) == (
            {"ram": "8"},
            {"ram": "16"},
        )


# ---------------------------------------------------------------- unique
class TestUnique:
    def test_a_unique_field_refuses_a_second_record_with_the_same_value(self, actor, org, make_item):
        define(actor, org, "asset_tag", is_unique=True)
        make_item("A", custom_fields={"asset_tag": "T-1"})
        with pytest.raises(ValidationFailed) as error:
            make_item("B", custom_fields={"asset_tag": "T-1"})
        assert problems(error.value) == {"custom_fields.asset_tag": "not_unique"}
        assert make_item("C", custom_fields={"asset_tag": "T-2"})

    def test_a_record_may_keep_its_own_value(self, actor, org, make_item):
        define(actor, org, "asset_tag", is_unique=True)
        item = make_item("A", custom_fields={"asset_tag": "T-1"})
        md.update_item(actor, item, {"custom_fields": {"asset_tag": "T-1"}, "name_en": "A2"})

    def test_other_organizations_do_not_count(self, two_orgs, actor, org, make_item):
        define(actor, org, "asset_tag", is_unique=True)
        make_item("A", custom_fields={"asset_tag": "T-1"})
        other = two_orgs.b
        define(other.user, other.organization, "asset_tag", is_unique=True)
        assert CustomFieldDefinition.objects.filter(code="asset_tag").count() == 2

    def test_a_field_with_duplicates_cannot_become_unique(self, actor, org, make_item):
        field = define(actor, org, "tag")
        make_item("A", custom_fields={"tag": "x"}), make_item("B", custom_fields={"tag": "x"})
        with pytest.raises(ConflictError) as error:
            md.update_custom_field(actor, field, {"is_unique": True})
        assert error.value.code == "duplicates_exist"

    def test_the_database_allows_one_value_per_record_and_field(self, actor, org, make_item):
        define(actor, org, "tag")
        item = make_item("A", custom_fields={"tag": "x"})
        row = CustomFieldValue.objects.get(entity_id=item.pk)
        with pytest.raises(IntegrityError), transaction.atomic():
            CustomFieldValue.objects.create(organization=org, definition=row.definition, entity_id=item.pk, value="y")

    def test_a_choice_in_use_cannot_be_removed_but_one_can_be_added(self, actor, org, make_item):
        field = define(actor, org, "colour", "CHOICE", choices=CHOICES)
        make_item("A", custom_fields={"colour": "red"})
        md.update_custom_field(actor, field, {"choices": [*CHOICES, {"value": "green", "label_en": "Green"}]})
        with pytest.raises(ConflictError) as error:
            md.update_custom_field(actor, field, {"choices": [CHOICES[1]]})
        assert error.value.code == "choice_in_use"
        md.update_custom_field(actor, field, {"choices": [CHOICES[0], CHOICES[1]]})  # removing an unused one is fine


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_requests_cannot_both_take_a_unique_value(two_orgs, actor, org):
    category = md.create_category(actor, org, {"code": "C", "name_en": "C"})
    unit = md.create_uom(actor, org, {"code": "EACH", "name_en": "Each", "uom_class": "COUNT"})
    item_type = md.create_item_type(actor, org, {"code": "T", "name_en": "T", "default_uom": unit.pk})
    define(actor, org, "asset_tag", is_unique=True)
    barrier, outcomes = threading.Barrier(2), []
    lock = threading.Lock()

    def work(n: int) -> None:
        try:
            barrier.wait(timeout=30)
            md.create_item(
                actor, org,
                {"name_en": f"Item {n}", "category": category.pk, "item_type": item_type.pk, "custom_fields": {"asset_tag": "SAME"}},  # noqa: E501
            )  # fmt: skip
            result = "created"
        except ValidationFailed:
            result = "refused"
        except BaseException as exc:  # reported in the main thread
            result = repr(exc)
        finally:
            connection.close()
        with lock:
            outcomes.append(result)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert sorted(outcomes) == ["created", "refused"]
    assert CustomFieldValue.objects.filter(value="SAME").count() == 1
