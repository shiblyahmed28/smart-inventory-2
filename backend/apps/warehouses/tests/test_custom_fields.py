"""Custom field values on warehouses (4.4): stored with the warehouse, required / unique checks, audit, other
organization."""

from __future__ import annotations

import pytest

from core.audit.models import AuditLog

pytestmark = pytest.mark.django_db

API = "/api/v1"


def define(client, code: str = "fire_cert", **extra):
    body = {"entity": "WAREHOUSE", "code": code, "label_en": "Fire certificate", "data_type": "TEXT", **extra}
    created = client.post(f"{API}/custom-fields/", body, format="json")
    assert created.status_code == 201, created.content
    return created.json()


def make(client, code: str, **extra):
    return client.post(f"{API}/warehouses/", {"code": code, "name_en": f"Store {code}", **extra}, format="json")


class TestWarehouseCustomFields:
    def test_value_is_stored_returned_in_list_and_detail_and_changed(self, two_orgs):
        client = two_orgs.a.client
        define(client)
        created = make(client, "WH-CF", custom_fields={"fire_cert": "FC-1"})
        assert created.status_code == 201, created.content
        row = created.json()
        assert row["custom_fields"] == {"fire_cert": "FC-1"}
        assert client.get(f"{API}/warehouses/{row['id']}/").json()["custom_fields"] == {"fire_cert": "FC-1"}
        listed = client.get(f"{API}/warehouses/?code=WH-CF").json()["results"]
        assert listed[0]["custom_fields"] == {"fire_cert": "FC-1"}
        changed = client.patch(
            f"{API}/warehouses/{row['id']}/", {"custom_fields": {"fire_cert": "FC-2"}}, format="json"
        )
        assert changed.status_code == 200 and changed.json()["custom_fields"] == {"fire_cert": "FC-2"}
        cleared = client.patch(f"{API}/warehouses/{row['id']}/", {"custom_fields": {"fire_cert": ""}}, format="json")
        assert cleared.status_code == 200 and cleared.json()["custom_fields"] == {}

    def test_a_change_without_custom_fields_keeps_the_values(self, two_orgs):
        client = two_orgs.a.client
        define(client)
        row = make(client, "WH-KEEP", custom_fields={"fire_cert": "FC-9"}).json()
        patched = client.patch(f"{API}/warehouses/{row['id']}/", {"name_en": "Renamed"}, format="json")
        assert patched.status_code == 200 and patched.json()["custom_fields"] == {"fire_cert": "FC-9"}

    def test_required_unique_and_unknown_fields_are_refused_together(self, two_orgs):
        client = two_orgs.a.client
        define(client, is_required=True, is_unique=True)
        missing = make(client, "WH-1")
        assert missing.status_code == 400
        assert missing.json()["error"]["details"][0]["field"] == "custom_fields.fire_cert"
        assert missing.json()["error"]["details"][0]["code"] == "required"
        assert make(client, "WH-1", custom_fields={"fire_cert": "X"}).status_code == 201
        repeat = make(client, "WH-2", custom_fields={"fire_cert": "X"})
        assert repeat.status_code == 400 and repeat.json()["error"]["details"][0]["code"] == "not_unique"
        unknown = make(client, "WH-3", custom_fields={"fire_cert": "Y", "nope": "1"})
        assert unknown.status_code == 400 and unknown.json()["error"]["details"][0]["code"] == "unknown_field"
        # nothing was left behind by the refused requests
        assert [r["code"] for r in client.get(f"{API}/warehouses/").json()["results"]] == ["WH-1"]

    def test_the_audit_log_records_the_values(self, two_orgs):
        client = two_orgs.a.client
        define(client)
        row = make(client, "WH-AUD", custom_fields={"fire_cert": "FC-A"}).json()
        client.patch(f"{API}/warehouses/{row['id']}/", {"custom_fields": {"fire_cert": "FC-B"}}, format="json")
        updated = AuditLog.objects.filter(action="warehouses.warehouse.updated", object_id=row["id"]).latest("at")
        assert "FC-A" in str(updated.changes) and "FC-B" in str(updated.changes)

    def test_another_organizations_field_is_not_visible(self, two_orgs):
        define(two_orgs.b.client)
        row = make(two_orgs.a.client, "WH-ISO", custom_fields={"fire_cert": "FC"})
        assert row.status_code == 400  # organization A has no such field
        assert row.json()["error"]["details"][0]["code"] == "unknown_field"

    def test_a_field_for_another_entity_does_not_apply(self, two_orgs):
        client = two_orgs.a.client
        define(client, entity="SUPPLIER")
        assert make(client, "WH-S").status_code == 201  # a required SUPPLIER field is no business of a warehouse
