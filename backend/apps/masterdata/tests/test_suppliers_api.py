"""Endpoints of 3.3: /suppliers/ and /parties/ (2xx, 403, 404 other organization, 400, 409)."""

from __future__ import annotations

import pytest

from apps.masterdata import services as md
from core.organizations.services import create_org_unit
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

API = "/api/v1"
ITEM_VIEW, SUP_VIEW, SUP_MANAGE, PARTY_MANAGE = (
    "masterdata.item.view",
    "masterdata.supplier.view",
    "masterdata.supplier.manage",
    "masterdata.party.manage",
)


def url(route: str, pk=None, tail: str = "") -> str:
    return f"{API}/{route}/" + (f"{pk}/" if pk else "") + tail


SUPPLIER = {"code": "SUP-1", "name_en": "Padma Paper Mills", "name_bn": "পদ্মা পেপার মিলস", "rating": 4}
CUSTOMER = {"party_type": "CUSTOMER", "name_en": "Port Site Office", "name_bn": "বন্দর সাইট অফিস"}


class TestSuppliersEndpoint:
    def test_create_read_change_deactivate_reactivate(self, two_orgs):
        client = two_orgs.a.client
        created = client.post(
            url("suppliers"), {**SUPPLIER, "contact_person": "Nasima", "email": "n@x.test"}, format="json"
        )
        assert created.status_code == 201, created.content
        row = created.json()
        assert (row["code"], row["rating"], row["is_active"], row["custom_fields"]) == ("SUP-1", 4, True, {})
        assert client.get(url("suppliers", row["id"])).json()["name_bn"] == "পদ্মা পেপার মিলস"
        assert [r["id"] for r in client.get(url("suppliers")).json()["results"]] == [row["id"]]
        changed = client.patch(
            url("suppliers", row["id"]), {"phone": "02-1", "rating": None, "code": "NOPE"}, format="json"
        )
        assert changed.status_code == 200
        assert (changed.json()["phone"], changed.json()["rating"], changed.json()["code"]) == ("02-1", None, "SUP-1")
        assert client.delete(url("suppliers", row["id"])).json()["is_active"] is False
        assert client.get(url("suppliers") + "?is_active=true").json()["results"] == []
        assert client.post(url("suppliers", row["id"], "reactivate/")).json()["is_active"] is True

    def test_viewing_and_managing_are_different_permissions(self, two_orgs):
        org = two_orgs.a.organization
        row = two_orgs.a.client.post(url("suppliers"), SUPPLIER, format="json").json()
        reader = two_orgs.with_permissions(org, [SUP_VIEW])
        assert (
            reader.get(url("suppliers")).status_code == 200
            and reader.get(url("suppliers", row["id"])).status_code == 200
        )
        assert reader.post(url("suppliers"), {**SUPPLIER, "code": "X"}, format="json").status_code == 403
        assert reader.patch(url("suppliers", row["id"]), {"phone": "1"}, format="json").status_code == 403
        assert reader.delete(url("suppliers", row["id"])).status_code == 403
        assert reader.post(url("suppliers", row["id"], "reactivate/")).status_code == 403
        manager = two_orgs.with_permissions(org, [SUP_MANAGE])
        assert manager.post(url("suppliers"), {**SUPPLIER, "code": "X"}, format="json").status_code == 201
        assert manager.get(url("suppliers")).status_code == 403  # managing does not include reading

    def test_the_item_view_permission_does_not_open_suppliers(self, two_orgs):
        only_items = two_orgs.with_permissions(two_orgs.a.organization, [ITEM_VIEW])
        assert only_items.get(url("suppliers")).status_code == 403

    def test_a_member_with_no_permission_gets_403(self, two_orgs):
        nobody = two_orgs.nobody(two_orgs.a.organization)
        assert nobody.get(url("suppliers")).status_code == 403
        assert nobody.post(url("suppliers"), SUPPLIER, format="json").status_code == 403

    def test_a_narrow_role_cannot_write(self, two_orgs):
        org = two_orgs.a.organization
        unit = create_org_unit(None, org, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
        user = two_orgs.new_user()
        grant(user, org, [SUP_VIEW, SUP_MANAGE], "ORG_UNIT", default_org_unit=unit.pk)
        response = client_for(user, org).post(url("suppliers"), SUPPLIER, format="json")
        assert response.status_code == 403 and response.json()["error"]["code"] == "scope_too_narrow"

    def test_another_organization_is_404_and_invisible(self, two_orgs):
        row = two_orgs.a.client.post(url("suppliers"), SUPPLIER, format="json").json()
        other = two_orgs.b.client
        assert other.get(url("suppliers")).json()["results"] == []
        for call in (
            other.get(url("suppliers", row["id"])),
            other.patch(url("suppliers", row["id"]), {"phone": "1"}, format="json"),
            other.delete(url("suppliers", row["id"])),
            other.post(url("suppliers", row["id"], "reactivate/")),
        ):
            assert call.status_code == 404
        assert other.post(url("suppliers"), SUPPLIER, format="json").status_code == 201  # the code is free there

    @pytest.mark.parametrize(
        "bad",
        [
            {"name_en": ""},
            {"code": "has space"},
            {"code": ""},
            {"rating": 0},
            {"rating": 6},
            {"email": "not-an-email"},
            {"tin": "x" * 31},
        ],
    )
    def test_invalid_input_is_400(self, two_orgs, bad):
        assert two_orgs.a.client.post(url("suppliers"), {**SUPPLIER, **bad}, format="json").status_code == 400

    def test_a_missing_required_field_is_400_and_a_repeated_code_409(self, two_orgs):
        client = two_orgs.a.client
        assert client.post(url("suppliers"), {"code": "X"}, format="json").status_code == 400
        assert client.post(url("suppliers"), SUPPLIER, format="json").status_code == 201
        again = client.post(url("suppliers"), SUPPLIER, format="json")
        assert again.status_code == 409 and again.json()["error"]["code"] == "duplicate_code"

    def test_search_and_filters(self, two_orgs):
        client = two_orgs.a.client
        client.post(url("suppliers"), {**SUPPLIER, "contact_person": "Nasima", "tin": "123"}, format="json")
        client.post(
            url("suppliers"),
            {"code": "SUP-2", "name_en": "Jamuna Networks", "name_bn": "যমুনা", "rating": 5},
            format="json",
        )

        def names(query):
            return [r["name_en"] for r in client.get(url("suppliers") + query).json()["results"]]

        assert names("?search=nasima") == ["Padma Paper Mills"] and names("?search=যমুনা") == ["Jamuna Networks"]
        assert names("?search=123") == ["Padma Paper Mills"] and names("?search=zzz") == []
        assert names("?rating=5") == ["Jamuna Networks"] and names("?code=SUP-1") == ["Padma Paper Mills"]
        assert names("?ordering=-code") == ["Jamuna Networks", "Padma Paper Mills"]

    def test_custom_fields(self, two_orgs):
        client = two_orgs.a.client
        for body in (
            {
                "entity": "SUPPLIER",
                "code": "licence",
                "label_en": "Licence",
                "data_type": "TEXT",
                "is_required": True,
                "is_unique": True,
            },
        ):
            assert client.post(url("custom-fields"), body, format="json").status_code == 201
        missing = client.post(url("suppliers"), SUPPLIER, format="json")
        assert missing.status_code == 400 and missing.json()["error"]["details"][0]["field"] == "custom_fields.licence"
        one = client.post(url("suppliers"), {**SUPPLIER, "custom_fields": {"licence": "TL-1"}}, format="json")
        assert one.status_code == 201 and one.json()["custom_fields"] == {"licence": "TL-1"}
        repeat = client.post(
            url("suppliers"), {**SUPPLIER, "code": "S2", "custom_fields": {"licence": "TL-1"}}, format="json"
        )
        assert repeat.status_code == 400 and repeat.json()["error"]["details"][0]["code"] == "not_unique"
        assert [r["code"] for r in client.get(url("suppliers") + "?cf.licence=tl-1").json()["results"]] == ["SUP-1"]
        assert client.get(url("suppliers") + "?cf.licence=zzz").json()["results"] == []
        assert client.get(url("suppliers")).json()["results"][0]["custom_fields"] == {"licence": "TL-1"}


class TestPartiesEndpoint:
    def test_create_read_change_deactivate_reactivate(self, two_orgs):
        client = two_orgs.a.client
        created = client.post(url("parties"), CUSTOMER, format="json")
        assert created.status_code == 201, created.content
        row = created.json()
        assert (row["party_type"], row["name_en"], row["is_linked"], row["employee"]) == (
            "CUSTOMER",
            "Port Site Office",
            False,
            None,
        )
        assert client.get(url("parties", row["id"])).json()["name_bn"] == "বন্দর সাইট অফিস"
        changed = client.patch(url("parties", row["id"]), {"phone": "031-1", "party_type": "OTHER"}, format="json")
        assert changed.status_code == 200 and (changed.json()["phone"], changed.json()["party_type"]) == (
            "031-1",
            "CUSTOMER",
        )
        assert client.delete(url("parties", row["id"])).json()["is_active"] is False
        assert client.get(url("parties") + "?is_active=true").json()["results"] == []
        assert client.post(url("parties", row["id"], "reactivate/")).json()["is_active"] is True

    def test_a_linked_party_shows_the_current_name_of_its_employee(self, two_orgs, make_employee):
        client = two_orgs.a.client
        employee = make_employee("E-1", "Abdur Rahim", name_bn="আব্দুর রহিম", phone="01711")
        row = client.post(
            url("parties"), {"party_type": "EMPLOYEE", "employee": str(employee.pk)}, format="json"
        ).json()
        assert (row["is_linked"], row["name_en"], row["name_bn"], row["phone"]) == (
            True,
            "Abdur Rahim",
            "আব্দুর রহিম",
            "01711",
        )
        employee.name_en = "Abdur Rahim Sarker"
        employee.save()
        assert client.get(url("parties", row["id"])).json()["name_en"] == "Abdur Rahim Sarker"
        assert [r["name_en"] for r in client.get(url("parties") + "?search=sarker").json()["results"]] == [
            "Abdur Rahim Sarker"
        ]
        denied = client.patch(url("parties", row["id"]), {"name_en": "Other"}, format="json")
        assert denied.status_code == 400 and denied.json()["error"]["details"][0]["code"] == "linked_party"
        again = client.post(url("parties"), {"party_type": "EMPLOYEE", "employee": str(employee.pk)}, format="json")
        assert again.status_code == 409 and again.json()["error"]["code"] == "duplicate_party"

    def test_reading_needs_item_view_and_writing_the_party_permission(self, two_orgs):
        org = two_orgs.a.organization
        row = two_orgs.a.client.post(url("parties"), CUSTOMER, format="json").json()
        reader = two_orgs.with_permissions(org, [ITEM_VIEW])
        assert (
            reader.get(url("parties")).status_code == 200 and reader.get(url("parties", row["id"])).status_code == 200
        )
        assert reader.post(url("parties"), CUSTOMER, format="json").status_code == 403
        assert reader.patch(url("parties", row["id"]), {"phone": "1"}, format="json").status_code == 403
        assert reader.delete(url("parties", row["id"])).status_code == 403
        assert reader.post(url("parties", row["id"], "reactivate/")).status_code == 403
        manager = two_orgs.with_permissions(org, [ITEM_VIEW, PARTY_MANAGE])
        assert manager.post(url("parties"), {**CUSTOMER, "name_en": "Other site"}, format="json").status_code == 201
        assert two_orgs.with_permissions(org, [SUP_VIEW, SUP_MANAGE]).get(url("parties")).status_code == 403

    def test_a_member_with_no_permission_gets_403(self, two_orgs):
        nobody = two_orgs.nobody(two_orgs.a.organization)
        assert nobody.get(url("parties")).status_code == 403
        assert nobody.post(url("parties"), CUSTOMER, format="json").status_code == 403

    def test_a_narrow_role_cannot_write(self, two_orgs):
        org = two_orgs.a.organization
        unit = create_org_unit(None, org, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
        user = two_orgs.new_user()
        grant(user, org, [ITEM_VIEW, PARTY_MANAGE], "ORG_UNIT", default_org_unit=unit.pk)
        response = client_for(user, org).post(url("parties"), CUSTOMER, format="json")
        assert response.status_code == 403 and response.json()["error"]["code"] == "scope_too_narrow"

    def test_another_organization_is_404_and_invisible(self, two_orgs, make_employee):
        row = two_orgs.a.client.post(url("parties"), CUSTOMER, format="json").json()
        other = two_orgs.b.client
        assert other.get(url("parties")).json()["results"] == []
        for call in (
            other.get(url("parties", row["id"])),
            other.patch(url("parties", row["id"]), {"phone": "1"}, format="json"),
            other.delete(url("parties", row["id"])),
            other.post(url("parties", row["id"], "reactivate/")),
        ):
            assert call.status_code == 404
        mine = make_employee("E-1")
        refused = other.post(url("parties"), {"party_type": "EMPLOYEE", "employee": str(mine.pk)}, format="json")
        assert refused.status_code == 400 and refused.json()["error"]["details"][0]["code"] == "not_found"

    @pytest.mark.parametrize(
        "body",
        [
            {"party_type": "MAGIC", "name_en": "x"},
            {"party_type": "CUSTOMER", "name_en": ""},
            {"party_type": "USER"},
            {"party_type": "EMPLOYEE"},
            {"party_type": "EMPLOYEE", "employee": "not-a-uuid"},
            {"party_type": "CUSTOMER", "name_en": "x", "employee": "11111111-1111-1111-1111-111111111111"},
            {"name_en": "No type"},
            {"party_type": "CUSTOMER", "name_en": "x", "email": "bad"},
        ],
    )
    def test_invalid_input_is_400(self, two_orgs, body):
        assert two_orgs.a.client.post(url("parties"), body, format="json").status_code == 400

    def test_search_across_types_and_filters(self, two_orgs, make_employee, make_unit):
        client = two_orgs.a.client
        md.party_for(make_employee("E-1", "Abdur Rahim"))
        md.party_for(make_unit("STORES", "Central Stores", name_bn="কেন্দ্রীয় ভান্ডার"))
        client.post(url("parties"), CUSTOMER, format="json")
        client.post(url("parties"), {"party_type": "CONTRACTOR", "name_en": "Bengal Civil Works"}, format="json")

        def names(query):
            return sorted(r["name_en"] for r in client.get(url("parties") + query).json()["results"])

        assert names("") == ["Abdur Rahim", "Bengal Civil Works", "Central Stores", "Port Site Office"]
        assert names("?search=rahim") == ["Abdur Rahim"] and names("?search=ভান্ডার") == ["Central Stores"]
        assert names("?party_type=CUSTOMER,CONTRACTOR") == ["Bengal Civil Works", "Port Site Office"]
        assert names("?party_type=EMPLOYEE") == ["Abdur Rahim"] and names("?is_linked=true") == [
            "Abdur Rahim",
            "Central Stores",
        ]
        assert names("?search=zzz") == []
