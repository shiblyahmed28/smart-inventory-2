"""Endpoints of 3.1: allowed (2xx), no permission (403), another organization (404), invalid input (400), conflict."""

from __future__ import annotations

import pytest

from apps.masterdata import services as md
from apps.masterdata.models import UOM, Category
from core.audit.models import AuditLog
from core.organizations.services import create_org_unit
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

API = "/api/v1"
VIEW, UOM_MANAGE, CATEGORY_MANAGE = "masterdata.item.view", "masterdata.uom.manage", "masterdata.category.manage"

# route -> (manage permission, create body, change body, field the change touches)
RESOURCES = {
    "uoms": (UOM_MANAGE, {"code": "PCS", "name_en": "Piece", "uom_class": "COUNT"}, {"name_bn": "পিস"}, "name_bn"),
    "categories": (CATEGORY_MANAGE, {"code": "PAPER", "name_en": "Paper"}, {"name_bn": "কাগজ"}, "name_bn"),
    "item-types": (
        CATEGORY_MANAGE,
        {"code": "ASSET", "name_en": "Asset"},
        {"is_returnable_default": True},
        "is_returnable_default",
    ),
    "brands": (CATEGORY_MANAGE, {"code": "ACME", "name_en": "Acme"}, {"country": "BD"}, "country"),
    "manufacturers": (CATEGORY_MANAGE, {"code": "ACME", "name_en": "Acme"}, {"country": "BD"}, "country"),
}


@pytest.fixture(params=sorted(RESOURCES))
def resource(request):
    manage, body, change, field = RESOURCES[request.param]
    return request.param, manage, body, change, field


def url(route: str, pk=None, tail: str = "") -> str:
    return f"{API}/{route}/" + (f"{pk}/" if pk else "") + tail


class TestEveryMaster:
    def test_create_read_change_deactivate_reactivate(self, two_orgs, resource):
        route, _, body, change, field = resource
        client = two_orgs.a.client
        created = client.post(url(route), body, format="json")
        assert created.status_code == 201, created.content
        row = created.json()
        assert row["code"] == body["code"] and row["is_active"] is True
        assert client.get(url(route, row["id"])).json()["id"] == row["id"]
        assert [r["id"] for r in client.get(url(route)).json()["results"]] == [row["id"]]

        changed = client.patch(url(route, row["id"]), change, format="json")
        assert changed.status_code == 200 and changed.json()[field] == change[field]

        gone = client.delete(url(route, row["id"]))
        assert gone.status_code == 200 and gone.json()["is_active"] is False
        assert client.get(url(route, row["id"])).status_code == 200  # still readable: it is never deleted
        assert client.get(url(route) + "?is_active=true").json()["results"] == []
        back = client.post(url(route, row["id"], "reactivate/"))
        assert back.status_code == 200 and back.json()["is_active"] is True
        assert AuditLog.objects.filter(object_id=row["id"]).count() == 4

    def test_a_reader_may_read_but_not_write(self, two_orgs, resource):
        route, _, body, change, _ = resource
        row = two_orgs.a.client.post(url(route), body, format="json").json()
        reader = two_orgs.with_permissions(two_orgs.a.organization, [VIEW])
        assert reader.get(url(route)).status_code == 200
        assert reader.get(url(route, row["id"])).status_code == 200
        assert reader.post(url(route), {**body, "code": "OTHER"}, format="json").status_code == 403
        assert reader.patch(url(route, row["id"]), change, format="json").status_code == 403
        assert reader.delete(url(route, row["id"])).status_code == 403
        assert reader.post(url(route, row["id"], "reactivate/")).status_code == 403

    def test_the_other_manage_permission_does_not_help(self, two_orgs, resource):
        route, manage, body, _, _ = resource
        wrong = CATEGORY_MANAGE if manage == UOM_MANAGE else UOM_MANAGE
        client = two_orgs.with_permissions(two_orgs.a.organization, [VIEW, wrong])
        assert client.post(url(route), body, format="json").status_code == 403

    def test_a_member_with_no_permission_gets_403(self, two_orgs, resource):
        route, _, body, _, _ = resource
        nobody = two_orgs.nobody(two_orgs.a.organization)
        assert nobody.get(url(route)).status_code == 403
        assert nobody.post(url(route), body, format="json").status_code == 403

    def test_another_organization_is_404_and_invisible(self, two_orgs, resource):
        route, _, body, change, _ = resource
        row = two_orgs.a.client.post(url(route), body, format="json").json()
        other = two_orgs.b.client
        assert other.get(url(route)).json()["results"] == []
        assert other.get(url(route, row["id"])).status_code == 404
        assert other.patch(url(route, row["id"]), change, format="json").status_code == 404
        assert other.delete(url(route, row["id"])).status_code == 404
        assert other.post(url(route, row["id"], "reactivate/")).status_code == 404
        assert other.post(url(route), body, format="json").status_code == 201  # the same code is free there

    @pytest.mark.parametrize("bad", [{"code": "has space"}, {"code": ""}, {"name_en": ""}, {"name_en": "  "}])
    def test_invalid_input_is_400(self, two_orgs, resource, bad):
        route, _, body, _, _ = resource
        response = two_orgs.a.client.post(url(route), {**body, **bad}, format="json")
        assert response.status_code == 400, response.content
        assert not UOM.objects.exists() or route != "uoms" or UOM.objects.count() == 0

    def test_a_missing_required_field_is_400(self, two_orgs, resource):
        route, _, body, _, _ = resource
        assert two_orgs.a.client.post(url(route), {"code": body["code"]}, format="json").status_code == 400

    def test_a_repeated_code_is_409(self, two_orgs, resource):
        route, _, body, _, _ = resource
        assert two_orgs.a.client.post(url(route), body, format="json").status_code == 201
        again = two_orgs.a.client.post(url(route), body, format="json")
        assert again.status_code == 409 and again.json()["error"]["code"] == "duplicate_code"

    def test_a_narrow_role_cannot_write(self, two_orgs, resource):
        route, manage, body, _, _ = resource
        org = two_orgs.a.organization
        unit = create_org_unit(None, org, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
        user = two_orgs.new_user()
        grant(user, org, [VIEW, manage], "ORG_UNIT", default_org_unit=unit.pk)
        response = client_for(user, org).post(url(route), body, format="json")
        assert response.status_code == 403 and response.json()["error"]["code"] == "scope_too_narrow"

    def test_search_and_filters(self, two_orgs, resource):
        route, _, body, _, _ = resource
        client = two_orgs.a.client
        client.post(url(route), body, format="json")
        assert len(client.get(url(route) + f"?search={body['name_en'][:3].lower()}").json()["results"]) == 1
        assert client.get(url(route) + "?search=zzzz").json()["results"] == []
        assert len(client.get(url(route) + f"?code={body['code']}").json()["results"]) == 1
        assert client.get(url(route) + "?code=NOPE").json()["results"] == []


class TestUnitsEndpoint:
    def test_the_class_must_be_known(self, two_orgs):
        body = {"code": "X", "name_en": "X", "uom_class": "MAGIC"}
        assert two_orgs.a.client.post(url("uoms"), body, format="json").status_code == 400

    def test_code_and_class_are_not_changed_by_a_patch(self, two_orgs):
        row = two_orgs.a.client.post(url("uoms"), RESOURCES["uoms"][1], format="json").json()
        response = two_orgs.a.client.patch(url("uoms", row["id"]), {"code": "ZZ", "uom_class": "WEIGHT"}, format="json")
        assert response.status_code == 200
        assert (response.json()["code"], response.json()["uom_class"]) == ("PCS", "COUNT")


class TestConversionsEndpoint:
    @pytest.fixture
    def pair(self, two_orgs):
        org = two_orgs.a.organization
        make = lambda code, cls="COUNT": md.create_uom(  # noqa: E731
            two_orgs.a.user, org, {"code": code, "name_en": code, "uom_class": cls}
        )
        return make("BOX"), make("PCS"), make("KG", "WEIGHT")

    def body(self, a, b, factor="12"):
        return {"from_uom": str(a.pk), "to_uom": str(b.pk), "factor": factor}

    def test_create_change_deactivate(self, two_orgs, pair):
        box, pcs, _ = pair
        client = two_orgs.a.client
        created = client.post(url("uom-conversions"), self.body(box, pcs), format="json")
        assert created.status_code == 201, created.content
        row = created.json()
        assert (row["from_code"], row["to_code"], row["factor"], row["item"]) == (
            "BOX",
            "PCS",
            "12.000000000000",
            None,
        )
        changed = client.patch(url("uom-conversions", row["id"]), {"factor": "10.5"}, format="json")
        assert changed.status_code == 200 and changed.json()["factor"] == "10.500000000000"
        assert client.delete(url("uom-conversions", row["id"])).json()["is_active"] is False
        assert client.post(url("uom-conversions", row["id"], "reactivate/")).json()["is_active"] is True

    def test_invalid_input_is_400(self, two_orgs, pair):
        box, pcs, kg = pair
        client = two_orgs.a.client
        for body in (
            self.body(box, pcs, "0"),
            self.body(box, pcs, "-2"),
            self.body(box, pcs, "abc"),
            self.body(box, box),
            self.body(box, kg),  # across classes
            {"from_uom": str(box.pk)},
        ):
            assert client.post(url("uom-conversions"), body, format="json").status_code == 400, body

    def test_a_repeated_pair_is_409(self, two_orgs, pair):
        box, pcs, _ = pair
        client = two_orgs.a.client
        client.post(url("uom-conversions"), self.body(box, pcs), format="json")
        assert client.post(url("uom-conversions"), self.body(pcs, box, "2"), format="json").status_code == 409

    def test_units_of_another_organization_are_400_not_found(self, two_orgs, pair):
        foreign = md.create_uom(
            two_orgs.b.user, two_orgs.b.organization, {"code": "PCS", "name_en": "P", "uom_class": "COUNT"}
        )
        box, _, _ = pair
        response = two_orgs.a.client.post(url("uom-conversions"), self.body(box, foreign), format="json")
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["code"] == "not_found"

    def test_permissions_and_other_organization(self, two_orgs, pair):
        box, pcs, _ = pair
        row = two_orgs.a.client.post(url("uom-conversions"), self.body(box, pcs), format="json").json()
        reader = two_orgs.with_permissions(two_orgs.a.organization, [VIEW])
        assert reader.get(url("uom-conversions")).status_code == 200
        assert reader.post(url("uom-conversions"), self.body(box, pcs), format="json").status_code == 403
        assert two_orgs.nobody(two_orgs.a.organization).get(url("uom-conversions")).status_code == 403
        assert two_orgs.b.client.get(url("uom-conversions", row["id"])).status_code == 404
        assert two_orgs.b.client.get(url("uom-conversions")).json()["results"] == []


class TestCategoriesEndpoint:
    def post(self, client, code, parent=None):
        return client.post(url("categories"), {"code": code, "name_en": code, "parent": parent}, format="json")

    def test_a_category_has_a_parent_and_a_depth(self, two_orgs):
        client = two_orgs.a.client
        root = self.post(client, "A").json()
        child = self.post(client, "B", root["id"]).json()
        assert (root["parent"], root["depth"], child["parent"], child["depth"]) == (None, 1, root["id"], 2)
        assert child["path"].startswith(root["path"])

    def test_the_tree(self, two_orgs):
        client = two_orgs.a.client
        a = self.post(client, "A").json()
        self.post(client, "B", a["id"])
        self.post(client, "C")
        gone = self.post(client, "D").json()
        client.delete(url("categories", gone["id"]))
        tree = client.get(f"{API}/categories/tree/").json()
        assert [n["code"] for n in tree] == ["A", "C"]
        assert [c["code"] for c in tree[0]["children"]] == ["B"]
        assert [n["code"] for n in client.get(f"{API}/categories/tree/?include_inactive=true").json()] == [
            "A",
            "C",
            "D",
        ]

    def test_the_tree_shows_only_my_organization_and_needs_view(self, two_orgs):
        self.post(two_orgs.a.client, "A")
        assert two_orgs.b.client.get(f"{API}/categories/tree/").json() == []
        assert two_orgs.nobody(two_orgs.a.organization).get(f"{API}/categories/tree/").status_code == 403

    def test_moving_under_a_descendant_is_400_and_a_valid_move_works(self, two_orgs):
        client = two_orgs.a.client
        a = self.post(client, "A").json()
        b = self.post(client, "B", a["id"]).json()
        c = self.post(client, "C", b["id"]).json()
        bad = client.post(url("categories", a["id"], "move/"), {"parent": c["id"]}, format="json")
        assert bad.status_code == 400 and bad.json()["error"]["details"][0]["code"] == "cycle"
        ok = client.post(url("categories", c["id"], "move/"), {"parent": None}, format="json")
        assert ok.status_code == 200 and ok.json()["depth"] == 1 and ok.json()["parent"] is None
        assert client.post(url("categories", c["id"], "move/"), {}, format="json").status_code == 400

    def test_move_needs_permission_and_the_right_organization(self, two_orgs):
        a = self.post(two_orgs.a.client, "A").json()
        b = self.post(two_orgs.a.client, "B").json()
        reader = two_orgs.with_permissions(two_orgs.a.organization, [VIEW])
        assert reader.post(url("categories", a["id"], "move/"), {"parent": b["id"]}, format="json").status_code == 403
        assert (
            two_orgs.b.client.post(url("categories", a["id"], "move/"), {"parent": None}, format="json").status_code
            == 404
        )

    def test_a_parent_of_another_organization_is_400(self, two_orgs):
        foreign = self.post(two_orgs.b.client, "A").json()
        assert self.post(two_orgs.a.client, "B", foreign["id"]).status_code == 400

    def test_a_deactivated_category_is_rejected_as_a_parent_and_a_default(self, two_orgs):
        client = two_orgs.a.client
        root = self.post(client, "A").json()
        client.delete(url("categories", root["id"]))
        assert self.post(client, "B", root["id"]).status_code == 400
        body = {"code": "T", "name_en": "T", "default_category": root["id"]}
        assert client.post(url("item-types"), body, format="json").status_code == 400

    def test_deactivating_a_parent_with_active_children_is_409(self, two_orgs):
        client = two_orgs.a.client
        root = self.post(client, "A").json()
        self.post(client, "B", root["id"])
        assert client.delete(url("categories", root["id"])).status_code == 409


class TestItemTypesEndpoint:
    def test_defaults_and_references(self, two_orgs):
        client = two_orgs.a.client
        unit = client.post(url("uoms"), RESOURCES["uoms"][1], format="json").json()
        category = client.post(url("categories"), {"code": "C", "name_en": "C"}, format="json").json()
        created = client.post(
            url("item-types"),
            {"code": "SPARE", "name_en": "Spare", "default_tracking_mode": "LOT", "default_uom": unit["id"],
             "default_category": category["id"], "is_returnable_default": True},
            format="json",
        )  # fmt: skip
        assert created.status_code == 201, created.content
        row = created.json()
        assert (row["default_tracking_mode"], row["default_uom"], row["default_category"]) == (
            "LOT",
            unit["id"],
            category["id"],
        )

    def test_invalid_input_is_400(self, two_orgs):
        client = two_orgs.a.client
        for extra in ({"default_tracking_mode": "MAGIC"}, {"default_uom": "not-a-uuid"},
                      {"default_uom": "11111111-1111-1111-1111-111111111111"}):  # fmt: skip
            response = client.post(url("item-types"), {"code": "T", "name_en": "T", **extra}, format="json")
            assert response.status_code == 400, extra

    def test_a_unit_of_another_organization_is_400(self, two_orgs):
        foreign = two_orgs.b.client.post(url("uoms"), RESOURCES["uoms"][1], format="json").json()
        body = {"code": "T", "name_en": "T", "default_uom": foreign["id"]}
        assert two_orgs.a.client.post(url("item-types"), body, format="json").status_code == 400

    def test_a_deactivated_unit_is_rejected(self, two_orgs):
        client = two_orgs.a.client
        unit = client.post(url("uoms"), RESOURCES["uoms"][1], format="json").json()
        client.delete(url("uoms", unit["id"]))
        body = {"code": "T", "name_en": "T", "default_uom": unit["id"]}
        assert client.post(url("item-types"), body, format="json").status_code == 400


def test_the_depth_limit_comes_from_the_settings_registry(two_orgs):
    client = two_orgs.a.client
    saved = client.put(
        f"{API}/settings/masterdata.category_max_depth/", {"value": 1, "level": "ORGANIZATION"}, format="json"
    )
    assert saved.status_code == 200, saved.content
    root = client.post(url("categories"), {"code": "A", "name_en": "A"}, format="json").json()
    deeper = client.post(url("categories"), {"code": "B", "name_en": "B", "parent": root["id"]}, format="json")
    assert deeper.status_code == 400 and deeper.json()["error"]["details"][0]["code"] == "too_deep"
    assert Category.objects.count() == 1
