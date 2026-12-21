"""Receiver parties (3.3): linked parties show the current name of their record; `party_for` makes them on first use."""

from __future__ import annotations

import threading

import pytest
from django.db import IntegrityError, connection, transaction

from apps.masterdata import selectors
from apps.masterdata import services as md
from apps.masterdata.models import Party
from core.accounts import services as accounts
from core.audit.models import AuditLog
from core.common.exceptions import ConflictError, PermissionDeniedError, ValidationFailed
from core.organizations.services import create_org_unit
from core.organizations.tests.fixtures import grant

pytestmark = pytest.mark.django_db


def codes(error: ValidationFailed) -> list[str]:
    return [str(d["code"]) for d in error.details]


class TestPartyFor:
    def test_an_employee_gets_a_party_and_it_shows_the_employees_current_name(self, org, make_employee):
        employee = make_employee("E-7", "Abdur Rahim", name_bn="আব্দুর রহিম", phone="01700", email="a@x.test")
        party = md.party_for(employee)
        assert (party.party_type, party.employee_id, party.organization_id) == ("EMPLOYEE", employee.pk, org.pk)
        assert (party.display_name_en, party.display_name_bn) == ("Abdur Rahim", "আব্দুর রহিম")
        assert (party.display_phone, party.display_email) == ("01700", "a@x.test")
        employee.name_en, employee.name_bn, employee.phone = "Abdur Rahim Sarker", "আব্দুর রহিম সরকার", "01800"
        employee.save()
        party = Party.objects.get(pk=party.pk)  # read again from the database: nothing was copied
        assert (party.display_name_en, party.display_name_bn, party.display_phone) == (
            "Abdur Rahim Sarker", "আব্দুর রহিম সরকার", "01800",
        )  # fmt: skip
        assert (party.name_en, party.name_bn, party.phone) == ("", "", "")  # the party itself holds no copy

    def test_the_second_call_returns_the_same_party(self, make_employee):
        employee = make_employee()
        assert md.party_for(employee).pk == md.party_for(employee).pk
        assert Party.objects.count() == 1

    def test_the_renamed_employee_through_the_real_service(self, actor, org, make_employee):
        employee = make_employee("E-1", "Old Name")
        party = md.party_for(employee)
        accounts.update_employee(actor, org, employee, {"name_en": "New Name"})
        assert Party.objects.get(pk=party.pk).display_name_en == "New Name"

    def test_a_unit_is_a_department_or_an_office(self, make_unit):
        assert md.party_for(make_unit("STORES", "Stores")).party_type == "DEPARTMENT"
        assert md.party_for(make_unit("HO", "Head Office", type="OFFICE")).party_type == "OFFICE"

    def test_a_unit_party_shows_the_units_current_name(self, make_unit):
        unit = make_unit("STORES", "Stores")
        party = md.party_for(unit)
        unit.name_en, unit.name_bn = "Central Stores", "কেন্দ্রীয় ভান্ডার"
        unit.save()
        again = Party.objects.get(pk=party.pk)
        assert (again.display_name_en, again.display_name_bn) == ("Central Stores", "কেন্দ্রীয় ভান্ডার")

    def test_a_user_needs_the_organization_and_a_membership(self, two_orgs, org):
        member = two_orgs.new_user()
        grant(member, org, [])
        member.display_name = "Rahima Khatun"
        member.save()
        party = md.party_for(member, organization=org)
        assert (party.party_type, party.display_name_en) == ("USER", "Rahima Khatun")
        with pytest.raises(ValueError):
            md.party_for(member)
        outsider = two_orgs.new_user()
        with pytest.raises(ValidationFailed):
            md.party_for(outsider, organization=org)

    def test_a_record_of_another_organization_is_not_found(self, two_orgs, org, make_employee):
        theirs = make_employee("E-9", organization=two_orgs.b.organization)
        with pytest.raises(ValidationFailed):
            md.party_for(theirs, organization=org)
        assert md.party_for(theirs).organization_id == two_orgs.b.organization.pk  # its own organization is used

    def test_something_else_has_no_party(self, org):
        with pytest.raises(TypeError):
            md.party_for(org)

    def test_a_deactivated_employee_still_gets_a_party(self, make_employee):
        employee = make_employee()
        employee.is_active = False
        employee.save()
        assert md.party_for(employee).display_name_en == "Abdur Rahim"  # history names people who have left

    def test_the_first_use_is_audited_as_the_system_or_the_actor(self, actor, make_employee):
        md.party_for(make_employee("E-1"))
        md.party_for(make_employee("E-2"), actor=actor)
        entries = AuditLog.objects.filter(action="masterdata.party.created").order_by("at")
        assert [e.actor_id for e in entries] == [None, actor.pk]


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_first_uses_make_one_party(two_orgs, org):
    from core.accounts.models import Employee

    employee = Employee.objects.create(organization=org, employee_no="E-1", name_en="Rahim")
    barrier, made, errors = threading.Barrier(8), [], []
    lock = threading.Lock()

    def work() -> None:
        try:
            barrier.wait(timeout=30)
            party = md.party_for(Employee.objects.get(pk=employee.pk))
            with lock:
                made.append(party.pk)
        except BaseException as exc:  # reported in the main thread
            with lock:
                errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert not errors, errors
    assert len(set(made)) == 1 and Party.objects.filter(employee=employee).count() == 1


class TestCreate:
    @pytest.mark.parametrize(
        "kind", ["EXTERNAL_PERSON", "CONTRACTOR", "ORGANIZATION", "CUSTOMER", "OTHER", "DEPARTMENT", "OFFICE"]
    )
    def test_a_party_without_a_link_has_its_own_names(self, actor, org, kind):
        party = md.create_party(
            actor, org, {"party_type": kind, "name_en": "Site A", "name_bn": "সাইট এ", "phone": "01", "address": "X"}
        )
        assert (party.display_name_en, party.display_name_bn, party.is_linked, party.party_type) == (
            "Site A",
            "সাইট এ",
            False,
            kind,
        )

    def test_an_unlinked_party_needs_a_name(self, actor, org):
        with pytest.raises(ValidationFailed) as error:
            md.create_party(actor, org, {"party_type": "CUSTOMER", "name_en": " "})
        assert codes(error.value) == ["required"]

    def test_linked_parties_for_each_kind(self, two_orgs, actor, org, make_employee, make_unit):
        member = two_orgs.new_user()
        grant(member, org, [])
        for body in (
            {"party_type": "USER", "user": member.pk},
            {"party_type": "EMPLOYEE", "employee": make_employee().pk},
            {"party_type": "DEPARTMENT", "org_unit": make_unit().pk},
            {"party_type": "OFFICE", "org_unit": make_unit("HO", "Head Office", type="OFFICE").pk},
        ):
            assert md.create_party(actor, org, body).is_linked

    @pytest.mark.parametrize("kind", ["USER", "EMPLOYEE"])
    def test_user_and_employee_parties_must_name_their_record(self, actor, org, kind):
        with pytest.raises(ValidationFailed) as error:
            md.create_party(actor, org, {"party_type": kind, "name_en": "x"})
        assert codes(error.value) == ["required"]

    def test_a_link_that_does_not_fit_the_type_is_refused(self, actor, org, make_employee, make_unit):
        with pytest.raises(ValidationFailed) as error:
            md.create_party(actor, org, {"party_type": "CUSTOMER", "name_en": "x", "employee": make_employee().pk})
        assert codes(error.value) == ["link_not_allowed"]
        with pytest.raises(ValidationFailed):
            md.create_party(
                actor, org, {"party_type": "EMPLOYEE", "employee": make_employee("E-2").pk, "org_unit": make_unit().pk}
            )

    def test_a_linked_party_takes_no_names_of_its_own(self, actor, org, make_employee):
        with pytest.raises(ValidationFailed) as error:
            md.create_party(
                actor, org, {"party_type": "EMPLOYEE", "employee": make_employee().pk, "name_en": "Different"}
            )
        assert codes(error.value) == ["linked_party"]

    def test_one_party_per_record(self, actor, org, make_employee):
        employee = make_employee()
        md.create_party(actor, org, {"party_type": "EMPLOYEE", "employee": employee.pk})
        with pytest.raises(ConflictError) as error:
            md.create_party(actor, org, {"party_type": "EMPLOYEE", "employee": employee.pk})
        assert error.value.code == "duplicate_party"
        assert md.party_for(employee).employee_id == employee.pk  # and party_for finds it

    def test_the_record_must_be_own_and_active(self, two_orgs, actor, org, make_employee):
        theirs = make_employee("E-9", organization=two_orgs.b.organization)
        with pytest.raises(ValidationFailed) as error:
            md.create_party(actor, org, {"party_type": "EMPLOYEE", "employee": theirs.pk})
        assert codes(error.value) == ["not_found"]
        gone = make_employee("E-3")
        gone.is_active = False
        gone.save()
        with pytest.raises(ValidationFailed) as error:
            md.create_party(actor, org, {"party_type": "EMPLOYEE", "employee": gone.pk})
        assert codes(error.value) == ["inactive"]
        with pytest.raises(ValidationFailed):
            md.create_party(actor, org, {"party_type": "USER", "user": two_orgs.b.user.pk})  # not a member here

    def test_a_narrow_role_cannot_write(self, two_orgs, org):
        unit = create_org_unit(None, org, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
        narrow = two_orgs.new_user()
        grant(narrow, org, ["masterdata.party.manage"], "ORG_UNIT", default_org_unit=unit.pk)
        with pytest.raises(PermissionDeniedError):
            md.create_party(narrow, org, {"party_type": "CUSTOMER", "name_en": "x"})


class TestChange:
    def test_an_unlinked_party_changes_its_names_and_contact(self, actor, org):
        party = md.create_party(actor, org, {"party_type": "CUSTOMER", "name_en": "Site A"})
        md.update_party(actor, party, {"name_en": "Site B", "name_bn": "সাইট বি", "phone": "02", "notes": "gate 3"})
        party.refresh_from_db()
        assert (party.name_en, party.name_bn, party.phone, party.notes) == ("Site B", "সাইট বি", "02", "gate 3")
        with pytest.raises(ValidationFailed):
            md.update_party(actor, party, {"name_en": ""})

    def test_a_linked_party_changes_only_address_and_notes(self, actor, org, make_employee):
        party = md.party_for(make_employee())
        with pytest.raises(ValidationFailed) as error:
            md.update_party(actor, party, {"name_en": "Other"})
        assert codes(error.value) == ["linked_party"]
        md.update_party(actor, party, {"address": "Room 4", "notes": "night shift"})
        party.refresh_from_db()
        assert (party.address, party.notes, party.display_name_en) == ("Room 4", "night shift", "Abdur Rahim")

    def test_the_type_and_link_never_change(self, actor, org, make_employee):
        party = md.party_for(make_employee())
        md.update_party(actor, party, {"party_type": "CUSTOMER", "employee": None, "address": "x"})
        party.refresh_from_db()
        assert (party.party_type, party.employee_id is not None) == ("EMPLOYEE", True)

    def test_deactivated_parties_are_rejected_on_new_documents(self, actor, org):
        party = md.create_party(actor, org, {"party_type": "CUSTOMER", "name_en": "Site A"})
        assert md.party_for_document(org, party.pk) == party and md.party_for_document(org, None) is None
        md.set_party_active(actor, party, False)
        with pytest.raises(ValidationFailed) as error:
            md.party_for_document(org, party.pk)
        assert codes(error.value) == ["inactive"]
        md.set_party_active(actor, party, True)
        assert md.party_for_document(org, party.pk) == party

    def test_changes_are_audited(self, actor, org):
        party = md.create_party(actor, org, {"party_type": "CUSTOMER", "name_en": "Site A"})
        md.update_party(actor, party, {"phone": "02"})
        md.set_party_active(actor, party, False)
        actions = list(AuditLog.objects.filter(object_id=party.pk).order_by("at").values_list("action", flat=True))
        assert actions == ["masterdata.party.created", "masterdata.party.updated", "masterdata.party.deactivated"]


class TestDatabaseRules:
    def test_the_link_must_fit_the_type(self, org, make_employee):
        employee = make_employee()
        bad = (
            {"party_type": "USER", "name_en": "x"},  # a USER without a user
            {"party_type": "EMPLOYEE", "name_en": "x"},
            {"party_type": "CUSTOMER", "name_en": "x", "employee": employee},  # a link where none is allowed
        )
        for fields in bad:
            with pytest.raises(IntegrityError), transaction.atomic():
                Party.objects.create(organization=org, **fields)

    def test_an_unlinked_party_needs_a_name(self, org):
        with pytest.raises(IntegrityError), transaction.atomic():
            Party.objects.create(organization=org, party_type="CUSTOMER", name_en="")

    def test_one_party_per_record(self, org, make_employee):
        employee = make_employee()
        Party.objects.create(organization=org, party_type="EMPLOYEE", employee=employee)
        with pytest.raises(IntegrityError), transaction.atomic():
            Party.objects.create(organization=org, party_type="EMPLOYEE", employee=employee)


class TestSearch:
    @pytest.fixture
    def parties(self, actor, org, make_employee, make_unit):
        md.party_for(make_employee("E-1", "Abdur Rahim", name_bn="আব্দুর রহিম", phone="01711"))
        md.party_for(make_unit("STORES", "Central Stores", name_bn="কেন্দ্রীয় ভান্ডার"))
        md.create_party(actor, org, {"party_type": "CUSTOMER", "name_en": "Rahim Brothers Site", "address": "Sylhet"})
        md.create_party(actor, org, {"party_type": "CONTRACTOR", "name_en": "Bengal Civil Works"})

    def found(self, org, **params):
        rows = selectors.filter_parties(selectors.parties(org), params)
        return sorted(r.display_name_en for r in rows)

    def test_search_covers_linked_and_own_names_across_types(self, org, parties):
        assert self.found(org, search="rahim") == ["Abdur Rahim", "Rahim Brothers Site"]
        assert self.found(org, search="রহিম") == ["Abdur Rahim"]
        assert self.found(org, search="কেন্দ্রীয়") == ["Central Stores"]
        assert self.found(org, search="E-1") == ["Abdur Rahim"] and self.found(org, search="01711") == ["Abdur Rahim"]
        assert self.found(org, search="stores") == ["Central Stores"]
        assert self.found(org, search="zzz") == []

    def test_search_follows_a_rename_of_the_linked_record(self, org, parties):
        from core.accounts.models import Employee

        Employee.objects.filter(employee_no="E-1").update(name_en="Abdur Rahman")
        assert self.found(org, search="rahman") == ["Abdur Rahman"]
        assert self.found(org, search="rahim") == ["Rahim Brothers Site"]

    def test_filter_by_type_and_link(self, org, parties):
        assert self.found(org, party_type="CUSTOMER") == ["Rahim Brothers Site"]
        assert self.found(org, party_type="customer, contractor") == ["Bengal Civil Works", "Rahim Brothers Site"]
        assert self.found(org, is_linked="true") == ["Abdur Rahim", "Central Stores"]
        assert self.found(org, is_linked="false") == ["Bengal Civil Works", "Rahim Brothers Site"]

    def test_other_organizations_are_never_searched(self, two_orgs, parties):
        assert self.found(two_orgs.b.organization, search="rahim") == []
