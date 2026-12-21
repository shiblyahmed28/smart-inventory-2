"""Suppliers (3.3): create, change, deactivate, custom fields, search, and the check a new document makes."""

from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction

from apps.masterdata import selectors
from apps.masterdata import services as md
from apps.masterdata.models import CustomFieldValue, Supplier
from core.audit.models import AuditLog
from core.common.exceptions import ConflictError, PermissionDeniedError, ValidationFailed
from core.organizations.services import create_org_unit
from core.organizations.tests.fixtures import grant

pytestmark = pytest.mark.django_db

BODY = {"code": "sup-1", "name_en": "Padma Paper Mills", "name_bn": "পদ্মা পেপার মিলস"}


def make(actor, org, **extra) -> Supplier:
    return md.create_supplier(actor, org, {**BODY, **extra})


def field(actor, org, code="licence", data_type="TEXT", **extra):
    return md.create_custom_field(
        actor, org, {"entity": "SUPPLIER", "code": code, "label_en": code.title(), "data_type": data_type, **extra}
    )


class TestCreate:
    def test_all_the_fields(self, actor, org):
        supplier = make(
            actor, org, contact_person="Nasima", phone="02-111", mobile="01711", email="s@x.test", address="Dhaka",
            tin="123456789012", bin_no="1234567890123", rating=4,
        )  # fmt: skip
        supplier.refresh_from_db()
        assert supplier.code == "SUP-1" and supplier.name_bn == "পদ্মা পেপার মিলস" and supplier.is_active
        assert (supplier.contact_person, supplier.tin, supplier.bin_no, supplier.rating) == (
            "Nasima",
            "123456789012",
            "1234567890123",
            4,
        )
        assert supplier.organization_id == org.pk

    def test_only_a_code_and_an_english_name_are_needed(self, actor, org):
        supplier = md.create_supplier(actor, org, {"code": "A", "name_en": "A"})
        assert (supplier.rating, supplier.email, supplier.phone) == (None, "", "")

    def test_a_repeated_code_is_409_but_free_in_another_organization(self, two_orgs, actor, org):
        make(actor, org)
        with pytest.raises(ConflictError) as error:
            make(actor, org, name_en="Again")
        assert error.value.code == "duplicate_code"
        assert make(two_orgs.b.user, two_orgs.b.organization).code == "SUP-1"

    @pytest.mark.parametrize(
        "bad",
        [{"name_en": " "}, {"code": "has space"}, {"rating": 0}, {"rating": 6}, {"rating": "5"}, {"rating": True}],
    )
    def test_invalid_input_is_400(self, actor, org, bad):
        with pytest.raises(ValidationFailed):
            make(actor, org, **bad)
        assert not Supplier.objects.exists()

    def test_the_database_keeps_the_rating_between_1_and_5(self, actor, org):
        supplier = make(actor, org)
        with pytest.raises(IntegrityError), transaction.atomic():
            Supplier.objects.filter(pk=supplier.pk).update(rating=9)

    def test_no_bank_details_are_stored(self):
        names = {f.name for f in Supplier._meta.get_fields()}
        assert not [n for n in names if any(word in n for word in ("bank", "account", "iban", "swift", "routing"))]

    def test_a_narrow_role_or_a_reader_cannot_write(self, two_orgs, org):
        unit = create_org_unit(None, org, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
        narrow, reader = two_orgs.new_user(), two_orgs.new_user()
        grant(narrow, org, ["masterdata.supplier.manage"], "ORG_UNIT", default_org_unit=unit.pk)
        grant(reader, org, ["masterdata.supplier.view"])
        for user in (narrow, reader):
            with pytest.raises(PermissionDeniedError):
                md.create_supplier(user, org, BODY)


class TestChange:
    def test_everything_but_the_code_changes(self, actor, org):
        supplier = make(actor, org, rating=2)
        md.update_supplier(actor, supplier, {"code": "OTHER", "name_en": "Padma", "email": "n@x.test", "rating": None})
        supplier.refresh_from_db()
        assert (supplier.code, supplier.name_en, supplier.email, supplier.rating) == (
            "SUP-1",
            "Padma",
            "n@x.test",
            None,
        )

    def test_a_bad_value_changes_nothing(self, actor, org):
        supplier = make(actor, org, rating=3)
        with pytest.raises(ValidationFailed):
            md.update_supplier(actor, supplier, {"name_en": "Renamed", "rating": 9})
        supplier.refresh_from_db()
        assert (supplier.name_en, supplier.rating) == ("Padma Paper Mills", 3)

    def test_deactivate_reactivate_and_edit_while_deactivated(self, actor, org):
        supplier = make(actor, org)
        md.set_supplier_active(actor, supplier, False)
        supplier.refresh_from_db()
        assert (supplier.is_active, supplier.deactivated_by_id) == (False, actor.pk)
        md.update_supplier(actor, supplier, {"phone": "02-999"})  # history can still be corrected
        md.set_supplier_active(actor, supplier, True)
        supplier.refresh_from_db()
        assert supplier.is_active and supplier.deactivated_at is None and supplier.phone == "02-999"

    def test_every_change_is_audited(self, actor, org):
        supplier = make(actor, org)
        md.update_supplier(actor, supplier, {"phone": "02-1"})
        md.set_supplier_active(actor, supplier, False)
        actions = list(AuditLog.objects.filter(object_id=supplier.pk).order_by("at").values_list("action", flat=True))
        assert actions == [
            "masterdata.supplier.created",
            "masterdata.supplier.updated",
            "masterdata.supplier.deactivated",
        ]
        assert AuditLog.objects.get(action="masterdata.supplier.updated").changes["after"] == {"phone": "02-1"}


class TestNewDocuments:
    """A receipt or purchase order (stubbed here) names a supplier through `supplier_for_document`."""

    @staticmethod
    def stub_document(organization, supplier_id):
        supplier = md.supplier_for_document(organization, supplier_id)
        return {"organization": organization.pk, "supplier": supplier}

    def test_an_active_supplier_is_accepted(self, actor, org):
        supplier = make(actor, org)
        assert self.stub_document(org, supplier.pk)["supplier"] == supplier

    def test_a_document_may_have_no_supplier(self, org):
        assert self.stub_document(org, None)["supplier"] is None

    def test_a_deactivated_supplier_is_rejected_on_a_new_document(self, actor, org):
        supplier = make(actor, org)
        md.set_supplier_active(actor, supplier, False)
        with pytest.raises(ValidationFailed) as error:
            self.stub_document(org, supplier.pk)
        assert (error.value.details[0]["field"], error.value.details[0]["code"]) == ("supplier", "inactive")
        md.set_supplier_active(actor, supplier, True)
        assert self.stub_document(org, supplier.pk)["supplier"] == supplier  # and again after reactivation

    def test_another_organizations_supplier_is_not_found(self, two_orgs, actor, org):
        theirs = make(two_orgs.b.user, two_orgs.b.organization)
        with pytest.raises(ValidationFailed) as error:
            self.stub_document(org, theirs.pk)
        assert error.value.details[0]["code"] == "not_found"


class TestCustomFields:
    def test_values_are_saved_checked_and_returned(self, actor, org):
        field(actor, org, "licence", is_unique=True, is_required=True)
        field(actor, org, "terms", "CHOICE", choices=[{"value": "NET30", "label_en": "Net 30"}])
        supplier = make(actor, org, custom_fields={"licence": "TL-1", "terms": "NET30"})
        assert selectors.custom_values_for([supplier], "SUPPLIER")[supplier.pk] == {"licence": "TL-1", "terms": "NET30"}

    def test_a_missing_required_field_is_400_with_its_path_and_nothing_is_saved(self, actor, org):
        field(actor, org, "licence", is_required=True)
        with pytest.raises(ValidationFailed) as error:
            make(actor, org)
        assert error.value.details == [
            {"field": "custom_fields.licence", "code": "required", "message": "This field is required."}
        ]
        assert not Supplier.objects.exists()

    def test_unique_values_cannot_repeat(self, actor, org):
        field(actor, org, "licence", is_unique=True)
        make(actor, org, custom_fields={"licence": "TL-1"})
        with pytest.raises(ValidationFailed) as error:
            make(actor, org, code="SUP-2", custom_fields={"licence": "TL-1"})
        assert error.value.details[0]["code"] == "not_unique"

    def test_an_item_field_is_not_a_supplier_field(self, actor, org):
        md.create_custom_field(actor, org, {"entity": "ITEM", "code": "ram", "label_en": "RAM", "data_type": "TEXT"})
        with pytest.raises(ValidationFailed) as error:
            make(actor, org, custom_fields={"ram": "8"})
        assert error.value.details[0]["code"] == "unknown_field"

    def test_supplier_and_item_fields_with_the_same_code_do_not_mix(self, actor, org, make_item):
        field(actor, org, "note", is_required=True)
        md.create_custom_field(actor, org, {"entity": "ITEM", "code": "note", "label_en": "Note", "data_type": "TEXT"})
        item = make_item("Pen", custom_fields={"note": "item side"})  # the required one belongs to suppliers
        supplier = make(actor, org, custom_fields={"note": "supplier side"})
        assert selectors.custom_values_for([item])[item.pk] == {"note": "item side"}
        assert selectors.custom_values_for([supplier], "SUPPLIER")[supplier.pk] == {"note": "supplier side"}
        assert CustomFieldValue.objects.count() == 2

    def test_changing_and_clearing_values(self, actor, org):
        field(actor, org, "licence")
        supplier = make(actor, org, custom_fields={"licence": "TL-1"})
        md.update_supplier(actor, supplier, {"custom_fields": {"licence": "TL-2"}})
        assert selectors.custom_values_for([supplier], "SUPPLIER")[supplier.pk] == {"licence": "TL-2"}
        md.update_supplier(actor, supplier, {"name_en": "Only a rename"})
        assert selectors.custom_values_for([supplier], "SUPPLIER")[supplier.pk] == {"licence": "TL-2"}
        md.update_supplier(actor, supplier, {"custom_fields": {"licence": ""}})
        assert selectors.custom_values_for([supplier], "SUPPLIER")[supplier.pk] == {}


class TestSearch:
    @pytest.fixture
    def three(self, actor, org):
        make(
            actor,
            org,
            code="A",
            name_en="Padma Paper Mills",
            name_bn="পদ্মা পেপার",
            contact_person="Nasima Begum",
            tin="111",
        )
        make(
            actor,
            org,
            code="B",
            name_en="Jamuna Networks",
            name_bn="যমুনা নেটওয়ার্কস",
            email="sales@jamuna.test",
            phone="02-555",
        )
        make(actor, org, code="C", name_en="Teesta Toner", mobile="01711000000", bin_no="999")

    def found(self, org, term):
        return sorted(
            selectors.filter_suppliers(selectors.suppliers(org), {"search": term}).values_list("code", flat=True)
        )

    def test_search_covers_names_contact_phone_email_and_tax_numbers(self, org, three):
        assert self.found(org, "padma") == ["A"] and self.found(org, "নেটওয়ার্ক") == ["B"]
        assert self.found(org, "nasima") == ["A"] and self.found(org, "JAMUNA.test") == ["B"]
        assert self.found(org, "555") == ["B"] and self.found(org, "0171100") == ["C"]
        assert self.found(org, "111") == ["A"] and self.found(org, "999") == ["C"]
        assert self.found(org, "zzz") == [] and len(self.found(org, "")) == 3

    def test_other_organizations_are_never_searched(self, two_orgs, three):
        assert self.found(two_orgs.b.organization, "padma") == []
