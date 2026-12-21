"""Endpoints of 3.2: /items/ and /custom-fields/ (2xx, 403, 404 out of scope or other org, 400, 422, 409)."""

from __future__ import annotations

from typing import Any

import pytest

from apps.masterdata import services as md
from apps.masterdata.api import serializers
from apps.masterdata.models import Item
from core.organizations.services import create_org_unit
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

API = "/api/v1"
VIEW, ITEM_CREATE, ITEM_EDIT, FIELD = (
    "masterdata.item.view",
    "masterdata.item.create",
    "masterdata.item.edit",
    "masterdata.customfield.manage",
)


def url(route: str, pk=None, tail: str = "") -> str:
    return f"{API}/{route}/" + (f"{pk}/" if pk else "") + tail


@pytest.fixture
def base(two_orgs):
    """A category, an item type and a unit in organization A, created through the services."""
    owner, org = two_orgs.a.user, two_orgs.a.organization
    unit = md.create_uom(owner, org, {"code": "PCS", "name_en": "Piece", "uom_class": "COUNT"})
    category = md.create_category(owner, org, {"code": "ICT", "name_en": "ICT", "sku_prefix": "ICT"})
    kind = md.create_item_type(owner, org, {"code": "CONS", "name_en": "Consumable", "default_uom": unit.pk})
    return {"unit": unit, "category": category, "kind": kind}


def body(base, **extra) -> dict:
    return {"name_en": "Laptop", "category": str(base["category"].pk), "item_type": str(base["kind"].pk), **extra}


class TestItems:
    def test_create_read_change_deactivate_reactivate(self, two_orgs, base):
        client = two_orgs.a.client
        created = client.post(url("items"), body(base, name_bn="ল্যাপটপ", legacy_code="PL-9"), format="json")
        assert created.status_code == 201, created.content
        row = created.json()
        assert row["sku"] == "ICT-00001" and row["tracking_mode"] == "BULK" and row["custom_fields"] == {}
        assert row["base_uom"] == str(base["unit"].pk) and row["has_movements"] is False
        assert client.get(url("items", row["id"])).json()["name_bn"] == "ল্যাপটপ"
        assert [r["id"] for r in client.get(url("items")).json()["results"]] == [row["id"]]

        changed = client.patch(url("items", row["id"]), {"name_en": "Laptop 14"}, format="json")
        assert changed.status_code == 200 and changed.json()["name_en"] == "Laptop 14"
        assert changed.json()["sku"] == "ICT-00001"  # the SKU stays

        gone = client.delete(url("items", row["id"]))
        assert gone.status_code == 200 and gone.json()["is_active"] is False
        assert client.get(url("items") + "?is_active=true").json()["results"] == []
        assert client.post(url("items", row["id"], "reactivate/")).json()["is_active"] is True

    def test_a_reader_reads_but_cannot_write(self, two_orgs, base):
        row = two_orgs.a.client.post(url("items"), body(base), format="json").json()
        reader = two_orgs.with_permissions(two_orgs.a.organization, [VIEW])
        assert reader.get(url("items")).status_code == 200 and reader.get(url("items", row["id"])).status_code == 200
        assert reader.post(url("items"), body(base, name_en="X"), format="json").status_code == 403
        assert reader.patch(url("items", row["id"]), {"name_en": "X"}, format="json").status_code == 403
        assert reader.delete(url("items", row["id"])).status_code == 403
        assert reader.post(url("items", row["id"], "reactivate/")).status_code == 403

    def test_create_and_edit_are_separate_permissions(self, two_orgs, base):
        org = two_orgs.a.organization
        creator = two_orgs.with_permissions(org, [VIEW, ITEM_CREATE])
        row = creator.post(url("items"), body(base), format="json")
        assert row.status_code == 201
        assert creator.patch(url("items", row.json()["id"]), {"name_en": "X"}, format="json").status_code == 403
        editor = two_orgs.with_permissions(org, [VIEW, ITEM_EDIT])
        assert editor.post(url("items"), body(base, name_en="Y"), format="json").status_code == 403
        assert editor.patch(url("items", row.json()["id"]), {"name_en": "X"}, format="json").status_code == 200

    def test_a_member_with_no_permission_gets_403(self, two_orgs, base):
        nobody = two_orgs.nobody(two_orgs.a.organization)
        assert nobody.get(url("items")).status_code == 403
        assert nobody.post(url("items"), body(base), format="json").status_code == 403

    def test_a_narrow_role_cannot_write(self, two_orgs, base):
        org = two_orgs.a.organization
        unit = create_org_unit(None, org, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
        user = two_orgs.new_user()
        grant(user, org, [VIEW, ITEM_CREATE, ITEM_EDIT], "ORG_UNIT", default_org_unit=unit.pk)
        response = client_for(user, org).post(url("items"), body(base), format="json")
        assert response.status_code == 403 and response.json()["error"]["code"] == "scope_too_narrow"

    def test_another_organization_is_404_and_invisible(self, two_orgs, base):
        row = two_orgs.a.client.post(url("items"), body(base), format="json").json()
        other = two_orgs.b.client
        assert other.get(url("items")).json()["results"] == []
        for call in (
            other.get(url("items", row["id"])),
            other.patch(url("items", row["id"]), {"name_en": "X"}, format="json"),
            other.delete(url("items", row["id"])),
            other.post(url("items", row["id"], "reactivate/")),
        ):
            assert call.status_code == 404
        assert other.get(url("items") + f"?category={base['category'].pk}").json()["results"] == []

    def test_a_category_of_another_organization_is_400(self, two_orgs, base):
        foreign = md.create_category(two_orgs.b.user, two_orgs.b.organization, {"code": "X", "name_en": "X"})
        response = two_orgs.a.client.post(url("items"), body(base, category=str(foreign.pk)), format="json")
        assert response.status_code == 400 and not Item.objects.exists()

    @pytest.mark.parametrize(
        "bad",
        [
            {"name_en": ""},
            {"category": "not-a-uuid"},
            {"tracking_mode": "MAGIC"},
            {"shelf_life_days": 0},
            {"standard_cost": "-1"},
            {"sku": "has space"},
        ],
    )
    def test_invalid_input_is_400(self, two_orgs, base, bad):
        response = two_orgs.a.client.post(url("items"), body(base, **bad), format="json")
        assert response.status_code == 400, response.content
        assert not Item.objects.exists()

    def test_a_missing_required_field_is_400(self, two_orgs, base):
        for missing in ("name_en", "category", "item_type"):
            data = body(base)
            data.pop(missing)
            assert two_orgs.a.client.post(url("items"), data, format="json").status_code == 400

    def test_a_repeated_sku_or_legacy_code_is_409(self, two_orgs, base):
        client = two_orgs.a.client
        assert client.post(url("items"), body(base, sku="A-1", legacy_code="L-1"), format="json").status_code == 201
        sku = client.post(url("items"), body(base, sku="A-1"), format="json")
        assert sku.status_code == 409 and sku.json()["error"]["code"] == "duplicate_code"
        legacy = client.post(url("items"), body(base, legacy_code="L-1"), format="json")
        assert legacy.status_code == 409 and legacy.json()["error"]["code"] == "duplicate_legacy_code"

    def test_the_tracking_mode_is_locked_after_movements_422(self, two_orgs, base):
        client = two_orgs.a.client
        row = client.post(url("items"), body(base), format="json").json()
        Item.objects.filter(pk=row["id"]).update(has_movements=True)
        response = client.patch(url("items", row["id"]), {"tracking_mode": "SERIALIZED"}, format="json")
        assert response.status_code == 422 and response.json()["error"]["code"] == "locked_after_movements"
        assert client.get(url("items", row["id"])).json()["tracking_mode"] == "BULK"
        assert client.patch(url("items", row["id"]), {"name_en": "Fine"}, format="json").status_code == 200

    def test_a_purchase_unit_without_a_conversion_is_400(self, two_orgs, base):
        box = md.create_uom(
            two_orgs.a.user, two_orgs.a.organization, {"code": "BOX", "name_en": "Box", "uom_class": "COUNT"}
        )
        response = two_orgs.a.client.post(url("items"), body(base, purchase_uom=str(box.pk)), format="json")
        assert response.status_code == 400 and response.json()["error"]["details"][0]["code"] == "no_conversion"

    def test_the_sku_cannot_be_changed_through_the_api(self, two_orgs, base):
        client = two_orgs.a.client
        row = client.post(url("items"), body(base), format="json").json()
        assert client.patch(url("items", row["id"]), {"sku": "OTHER"}, format="json").json()["sku"] == row["sku"]


class TestItemCustomFields:
    @pytest.fixture
    def fields(self, two_orgs):
        client = two_orgs.a.client
        for data in (
            {
                "entity": "ITEM",
                "code": "ram",
                "label_en": "RAM",
                "data_type": "TEXT",
                "is_required": True,
                "is_searchable": True,
            },
            {"entity": "ITEM", "code": "weight", "label_en": "Weight", "data_type": "NUMBER"},
        ):
            assert client.post(url("custom-fields"), data, format="json").status_code == 201

    def test_a_missing_required_custom_field_is_400_with_its_path(self, two_orgs, base, fields):
        response = two_orgs.a.client.post(url("items"), body(base), format="json")
        assert response.status_code == 400
        assert response.json()["error"]["details"] == [
            {"field": "custom_fields.ram", "code": "required", "message": "This field is required."}
        ]
        assert not Item.objects.exists()

    def test_values_are_saved_returned_filtered_and_searched(self, two_orgs, base, fields):
        client = two_orgs.a.client
        one = client.post(url("items"), body(base, custom_fields={"ram": "16 GB", "weight": "1.5"}), format="json")
        assert one.status_code == 201, one.content
        assert one.json()["custom_fields"] == {"ram": "16 GB", "weight": "1.5"}
        client.post(url("items"), body(base, name_en="Mouse", custom_fields={"ram": "n/a"}), format="json")
        listing = client.get(url("items")).json()["results"]
        assert {r["name_en"]: r["custom_fields"] for r in listing} == {
            "Laptop": {"ram": "16 GB", "weight": "1.5"},
            "Mouse": {"ram": "n/a"},
        }
        assert [r["name_en"] for r in client.get(url("items") + "?cf.ram=16%20gb").json()["results"]] == ["Laptop"]
        assert [r["name_en"] for r in client.get(url("items") + "?search=16%20GB").json()["results"]] == ["Laptop"]
        assert client.get(url("items") + "?cf.ram=zzz").json()["results"] == []

    def test_a_wrong_value_is_400_and_changes_nothing(self, two_orgs, base, fields):
        client = two_orgs.a.client
        row = client.post(url("items"), body(base, custom_fields={"ram": "8"}), format="json").json()
        response = client.patch(url("items", row["id"]), {"custom_fields": {"weight": "heavy"}}, format="json")
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["field"] == "custom_fields.weight"
        assert client.get(url("items", row["id"])).json()["custom_fields"] == {"ram": "8"}


class TestSearchAndFilters:
    @pytest.fixture
    def catalogue(self, two_orgs, base):
        client = two_orgs.a.client
        brand = client.post(url("brands"), {"code": "ACME", "name_en": "Acme"}, format="json").json()
        child = client.post(
            url("categories"), {"code": "LAP", "name_en": "Laptops", "parent": str(base["category"].pk)}, format="json"
        ).json()
        other = client.post(url("categories"), {"code": "FUR", "name_en": "Furniture"}, format="json").json()
        for data in (
            body(
                base, name_en="Laptop", name_bn="ল্যাপটপ", category=child["id"], brand=brand["id"], legacy_code="PL-100"
            ),
            body(base, name_en="Cable", name_bn="তার", legacy_code="PL-200"),
            body(base, name_en="Desk", name_bn="টেবিল", category=other["id"], tracking_mode="SERIALIZED"),
        ):
            assert client.post(url("items"), data, format="json").status_code == 201
        return {"brand": brand, "child": child, "other": other}

    def names(self, client, query: str) -> list[str]:
        return sorted(r["name_en"] for r in client.get(url("items") + query).json()["results"])

    def test_search(self, two_orgs, catalogue):
        client = two_orgs.a.client
        assert self.names(client, "?search=লাপ") == []  # a fragment that is not in any name
        assert self.names(client, "?search=ল্যাপ") == ["Laptop"]  # a Bangla fragment
        assert self.names(client, "?search=pl-2") == ["Cable"]  # legacy code, any case
        assert self.names(client, "?search=ICT-0000") == ["Cable", "Laptop"]  # SKU fragment
        assert self.names(client, "?search=zzz") == []

    def test_filters(self, two_orgs, base, catalogue):
        client = two_orgs.a.client
        assert self.names(client, f"?category={base['category'].pk}") == ["Cable", "Laptop"]  # includes sub-categories
        assert self.names(client, f"?category={catalogue['child']['id']}") == ["Laptop"]
        assert self.names(client, f"?category={catalogue['other']['id']}") == ["Desk"]
        assert self.names(client, f"?brand={catalogue['brand']['id']}") == ["Laptop"]
        assert self.names(client, "?tracking_mode=SERIALIZED") == ["Desk"]
        assert self.names(client, "?sku=ict-00001") == ["Laptop"]
        assert self.names(client, "?legacy_code=PL-200") == ["Cable"]
        assert self.names(client, "?category=not-a-uuid") == []

    def test_a_category_of_another_organization_filters_to_nothing(self, two_orgs, catalogue):
        foreign = md.create_category(two_orgs.b.user, two_orgs.b.organization, {"code": "X", "name_en": "X"})
        assert self.names(two_orgs.a.client, f"?category={foreign.pk}") == []

    def test_ordering_and_paging(self, two_orgs, catalogue):
        results = two_orgs.a.client.get(url("items") + "?ordering=-name_en&page_size=2").json()
        assert [r["name_en"] for r in results["results"]] == ["Laptop", "Desk"] and results["count"] == 3


class TestCustomFieldsEndpoint:
    DATA = {"entity": "ITEM", "code": "colour", "label_en": "Colour", "data_type": "CHOICE",
            "choices": [{"value": "red", "label_en": "Red"}]}  # fmt: skip

    def test_create_read_change_deactivate_reactivate(self, two_orgs):
        client = two_orgs.a.client
        created = client.post(url("custom-fields"), self.DATA, format="json")
        assert created.status_code == 201, created.content
        row = created.json()
        assert (row["code"], row["data_type"], row["is_active"]) == ("colour", "CHOICE", True)
        assert client.get(url("custom-fields", row["id"])).json()["choices"][0]["value"] == "red"
        changed = client.patch(url("custom-fields", row["id"]), {"label_bn": "রঙ", "is_required": True}, format="json")
        assert (
            changed.status_code == 200 and changed.json()["label_bn"] == "রঙ" and changed.json()["is_required"] is True
        )
        assert client.delete(url("custom-fields", row["id"])).json()["is_active"] is False
        assert client.get(url("custom-fields") + "?is_active=true").json()["results"] == []
        assert client.post(url("custom-fields", row["id"], "reactivate/")).json()["is_active"] is True

    def test_the_kind_of_a_field_cannot_be_changed(self, two_orgs):
        client = two_orgs.a.client
        row = client.post(url("custom-fields"), self.DATA, format="json").json()
        after = client.patch(
            url("custom-fields", row["id"]), {"data_type": "TEXT", "code": "other"}, format="json"
        ).json()
        assert (after["data_type"], after["code"]) == ("CHOICE", "colour")

    def test_view_permission_reads_but_only_the_manage_permission_writes(self, two_orgs):
        row = two_orgs.a.client.post(url("custom-fields"), self.DATA, format="json").json()
        reader = two_orgs.with_permissions(two_orgs.a.organization, [VIEW])
        assert reader.get(url("custom-fields")).status_code == 200
        assert reader.get(url("custom-fields", row["id"])).status_code == 200
        assert reader.post(url("custom-fields"), {**self.DATA, "code": "x"}, format="json").status_code == 403
        assert reader.patch(url("custom-fields", row["id"]), {"label_en": "X"}, format="json").status_code == 403
        assert reader.delete(url("custom-fields", row["id"])).status_code == 403
        assert reader.post(url("custom-fields", row["id"], "reactivate/")).status_code == 403
        manager = two_orgs.with_permissions(two_orgs.a.organization, [VIEW, FIELD])
        assert manager.post(url("custom-fields"), {**self.DATA, "code": "x"}, format="json").status_code == 201

    def test_a_member_with_no_permission_gets_403(self, two_orgs):
        nobody = two_orgs.nobody(two_orgs.a.organization)
        assert nobody.get(url("custom-fields")).status_code == 403
        assert nobody.post(url("custom-fields"), self.DATA, format="json").status_code == 403

    def test_another_organization_is_404(self, two_orgs):
        row = two_orgs.a.client.post(url("custom-fields"), self.DATA, format="json").json()
        other = two_orgs.b.client
        assert other.get(url("custom-fields")).json()["results"] == []
        assert other.get(url("custom-fields", row["id"])).status_code == 404
        assert other.patch(url("custom-fields", row["id"]), {"label_en": "X"}, format="json").status_code == 404
        assert other.delete(url("custom-fields", row["id"])).status_code == 404
        assert other.post(url("custom-fields", row["id"], "reactivate/")).status_code == 404
        assert other.post(url("custom-fields"), self.DATA, format="json").status_code == 201

    @pytest.mark.parametrize(
        "bad",
        [{"code": "Bad Code"}, {"code": ""}, {"label_en": ""}, {"data_type": "MAGIC"}, {"entity": "NOPE"},
         {"choices": []}, {"data_type": "TEXT"}, {"data_type": "REF", "choices": []}],
    )  # fmt: skip
    def test_invalid_input_is_400(self, two_orgs, bad):
        response = two_orgs.a.client.post(url("custom-fields"), {**self.DATA, **bad}, format="json")
        assert response.status_code == 400, response.content

    def test_a_repeated_code_is_409(self, two_orgs):
        assert two_orgs.a.client.post(url("custom-fields"), self.DATA, format="json").status_code == 201
        again = two_orgs.a.client.post(url("custom-fields"), self.DATA, format="json")
        assert again.status_code == 409 and again.json()["error"]["code"] == "duplicate_code"

    def test_filters(self, two_orgs):
        client = two_orgs.a.client
        client.post(url("custom-fields"), self.DATA, format="json")
        client.post(
            url("custom-fields"),
            {"entity": "SUPPLIER", "code": "gst", "label_en": "GST", "data_type": "TEXT"},
            format="json",
        )
        assert [r["code"] for r in client.get(url("custom-fields") + "?entity=SUPPLIER").json()["results"]] == ["gst"]
        assert [r["code"] for r in client.get(url("custom-fields") + "?data_type=CHOICE").json()["results"]] == [
            "colour"
        ]


def test_item_rules_can_be_created_through_the_conversions_endpoint(two_orgs, base):
    """A rule for one item may join units of different classes; the generic rule may not."""
    client = two_orgs.a.client
    item = client.post(url("items"), body(base), format="json").json()
    roll = client.post(url("uoms"), {"code": "ROLL", "name_en": "Roll", "uom_class": "COUNT"}, format="json").json()
    metre = client.post(
        url("uoms"), {"code": "M", "name_en": "Metre", "uom_class": "LENGTH", "decimals_allowed": True}, format="json"
    ).json()
    rule = {"from_uom": roll["id"], "to_uom": metre["id"], "factor": "90"}
    assert client.post(url("uom-conversions"), rule, format="json").status_code == 400
    made = client.post(url("uom-conversions"), {**rule, "item": item["id"]}, format="json")
    assert made.status_code == 201 and made.json()["item"] == item["id"]
    assert client.get(url("uom-conversions") + f"?item={item['id']}").json()["count"] == 1
    foreign = client.post(
        url("uom-conversions"), {**rule, "item": "11111111-1111-1111-1111-111111111111"}, format="json"
    )
    assert foreign.status_code == 400


def test_custom_fields_can_be_searched_by_code_and_label(two_orgs):
    """BUG-007: the search box of the Custom fields screen."""
    client = two_orgs.a.client
    for code, en, bn in (("warranty", "Warranty months", "ওয়ারেন্টি"), ("colour", "Colour", "রং")):
        body = {"entity": "ITEM", "code": code, "label_en": en, "label_bn": bn, "data_type": "TEXT"}
        assert client.post("/api/v1/custom-fields/", body, format="json").status_code == 201
    for term in ("warr", "months", "ওয়ারেন্টি"):
        reply = client.get("/api/v1/custom-fields/", {"search": term})
        assert reply.status_code == 200, reply.content[:300]
        found = reply.json()
        assert [x["code"] for x in found["results"]] == ["warranty"], term


def test_the_standard_cost_is_for_those_who_see_values_or_keep_items(two_orgs, base):
    owner = two_orgs.a.client
    made = owner.post(url("items"), body(base, standard_cost="12.50"), format="json")
    assert made.status_code == 201 and made.json()["standard_cost"] == "12.500000"
    viewer = two_orgs.new_user()
    grant(viewer, two_orgs.a.organization, [VIEW])
    client = client_for(viewer, two_orgs.a.organization)
    assert client.get(url("items", made.json()["id"])).json()["standard_cost"] is None
    assert client.get(url("items")).json()["results"][0]["standard_cost"] is None
    grant(viewer, two_orgs.a.organization, ["inventory.stock.view_value"])
    assert client.get(url("items", made.json()["id"])).json()["standard_cost"] == "12.500000"


def test_the_item_list_asks_about_costs_once_not_per_item(two_orgs, base, monkeypatch):
    owner = two_orgs.a.client
    for number in range(3):
        assert owner.post(url("items"), body(base, name_en=f"Item {number}"), format="json").status_code == 201
    asked: list[str] = []
    real = serializers.effective_scope

    def spy(user: Any, organization: Any, code: str) -> Any:
        asked.append(code)
        return real(user, organization, code)

    monkeypatch.setattr(serializers, "effective_scope", spy)
    assert len(owner.get(url("items")).json()["results"]) == 3
    assert len(asked) == 1, asked
