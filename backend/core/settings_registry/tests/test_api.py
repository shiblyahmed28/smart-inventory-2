"""Endpoints of the settings registry: 2xx, 403, 404, 400 and audit for each."""

from __future__ import annotations

import uuid

import pytest

from core.audit.models import AuditLog
from core.organizations.services import create_org_unit
from core.organizations.tests.fixtures import client_for, grant
from core.settings_registry.models import FeatureFlag, NumberSeries, SettingValue, TerminologyOverride

pytestmark = pytest.mark.django_db

VIEW, MANAGE = "settings.config.view", "settings.config.manage"
API = "/api/v1"
DATE_KEY = f"{API}/settings/org.date_format/"


def viewer(two_orgs):
    return two_orgs.with_permissions(two_orgs.a.organization, [VIEW])


@pytest.fixture
def unit_manager(two_orgs):
    """Holds `settings.config.manage`, but only for one organization unit."""
    organization = two_orgs.a.organization
    unit = create_org_unit(None, organization, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
    user = two_orgs.new_user()
    grant(user, organization, [VIEW, MANAGE], "ORG_UNIT", default_org_unit=unit.pk)
    return client_for(user, organization)


# ---------------------------------------------------------------- /settings/
class TestSettings:
    def test_list_shows_resolved_values_with_their_source(self, two_orgs):
        rows = {row["key"]: row for row in viewer(two_orgs).get(f"{API}/settings/").json()}
        assert rows["files.max_upload_mb"]["value"] == 10
        assert rows["files.max_upload_mb"]["source"] == "DEFAULT"
        assert rows["org.date_format"]["choices"]

    def test_put_for_the_organization(self, two_orgs):
        response = two_orgs.a.client.put(DATE_KEY, {"value": "YYYY-MM-DD"}, format="json")
        assert response.status_code == 200
        assert (response.json()["value"], response.json()["source"]) == ("YYYY-MM-DD", "ORGANIZATION")
        assert AuditLog.objects.filter(action="settings.value.changed", actor_id=two_orgs.a.user.pk).count() == 1

    def test_another_organization_keeps_its_own_value(self, two_orgs):
        two_orgs.a.client.put(DATE_KEY, {"value": "YYYY-MM-DD"}, format="json")
        assert two_orgs.b.client.get(DATE_KEY).json()["source"] == "DEFAULT"

    def test_null_removes_the_override(self, two_orgs):
        two_orgs.a.client.put(DATE_KEY, {"value": "YYYY-MM-DD"}, format="json")
        response = two_orgs.a.client.put(DATE_KEY, {"value": None}, format="json")
        assert response.json()["source"] == "DEFAULT"
        assert not SettingValue.objects.exists()

    def test_system_level_is_for_a_super_admin(self, two_orgs):
        body = {"level": "SYSTEM", "value": "DD-MM-YYYY"}
        assert two_orgs.a.client.put(DATE_KEY, body, format="json").status_code == 403
        assert two_orgs.super_client(two_orgs.a.organization).put(DATE_KEY, body, format="json").status_code == 200
        assert two_orgs.b.client.get(DATE_KEY).json()["source"] == "SYSTEM"

    @pytest.mark.parametrize("level", ["WAREHOUSE", "ITEM", "GALAXY"])
    def test_levels_not_open_yet_are_400(self, two_orgs, level):
        response = two_orgs.a.client.put(DATE_KEY, {"level": level, "value": "DD-MM-YYYY"}, format="json")
        assert response.status_code == 400

    @pytest.mark.parametrize("body", [{"value": "tomorrow"}, {"value": 7}, {}])
    def test_invalid_value_is_400(self, two_orgs, body):
        assert two_orgs.a.client.put(DATE_KEY, body, format="json").status_code == 400
        assert not SettingValue.objects.exists()

    def test_unknown_key_is_404(self, two_orgs):
        assert two_orgs.a.client.get(f"{API}/settings/no.such_key/").status_code == 404
        assert two_orgs.a.client.put(f"{API}/settings/no.such_key/", {"value": 1}, format="json").status_code == 404

    def test_no_permission_is_403(self, two_orgs):
        nobody = two_orgs.nobody(two_orgs.a.organization)
        assert nobody.get(f"{API}/settings/").status_code == 403
        assert nobody.get(DATE_KEY).status_code == 403
        assert viewer(two_orgs).put(DATE_KEY, {"value": "DD-MM-YYYY"}, format="json").status_code == 403

    def test_a_unit_scoped_manager_cannot_change_the_organization(self, unit_manager):
        response = unit_manager.put(DATE_KEY, {"value": "DD-MM-YYYY"}, format="json")
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "scope_too_narrow"


# ---------------------------------------------------------------- /feature-flags/
class TestFeatureFlags:
    URL = f"{API}/feature-flags/rfid/"

    def test_every_member_reads_them(self, two_orgs):
        response = two_orgs.nobody(two_orgs.a.organization).get(f"{API}/feature-flags/")
        assert response.status_code == 200
        assert {row["key"]: row["enabled"] for row in response.json()}["rfid"] is False

    def test_turn_on_and_clear(self, two_orgs):
        response = two_orgs.a.client.put(self.URL, {"enabled": True}, format="json")
        assert (response.status_code, response.json()["enabled"], response.json()["source"]) == (
            200, True, "ORGANIZATION",
        )  # fmt: skip
        response = two_orgs.a.client.put(self.URL, {"enabled": None}, format="json")
        assert (response.json()["enabled"], response.json()["source"]) == (False, "DEFAULT")
        actions = list(AuditLog.objects.filter(action__startswith="settings.module.").values_list("action", flat=True))
        assert sorted(actions) == ["settings.module.changed", "settings.module.cleared"]

    def test_change_an_existing_flag_and_clear_a_missing_one(self, two_orgs):
        two_orgs.a.client.put(self.URL, {"enabled": True}, format="json")
        assert two_orgs.a.client.put(self.URL, {"enabled": False}, format="json").json()["enabled"] is False
        assert two_orgs.b.client.put(self.URL, {"enabled": None}, format="json").status_code == 200
        assert FeatureFlag.objects.count() == 1

    def test_other_organizations_are_untouched(self, two_orgs):
        two_orgs.a.client.put(self.URL, {"enabled": True}, format="json")
        rows = {row["key"]: row["enabled"] for row in two_orgs.b.client.get(f"{API}/feature-flags/").json()}
        assert rows["rfid"] is False

    def test_system_level_is_for_a_super_admin(self, two_orgs):
        body = {"level": "SYSTEM", "enabled": True}
        assert two_orgs.a.client.put(self.URL, body, format="json").status_code == 403
        assert two_orgs.super_client(two_orgs.a.organization).put(self.URL, body, format="json").status_code == 200

    def test_no_permission_is_403(self, two_orgs):
        assert viewer(two_orgs).put(self.URL, {"enabled": True}, format="json").status_code == 403

    def test_unit_scope_is_403(self, unit_manager):
        assert unit_manager.put(self.URL, {"enabled": True}, format="json").status_code == 403

    def test_unknown_module_is_404(self, two_orgs):
        assert (
            two_orgs.a.client.put(f"{API}/feature-flags/teleport/", {"enabled": True}, format="json").status_code == 404
        )

    def test_invalid_input_is_400(self, two_orgs):
        assert two_orgs.a.client.put(self.URL, {"enabled": "perhaps"}, format="json").status_code == 400


# ---------------------------------------------------------------- /terminology/
class TestTerminology:
    URL = f"{API}/terminology/"
    BODY = {"key": "menu:warehouses", "text_en": "Stores", "text_bn": "ভান্ডার"}

    @pytest.fixture
    def term(self, two_orgs):
        response = two_orgs.a.client.post(self.URL, self.BODY, format="json")
        assert response.status_code == 201
        return response.json()

    def test_every_member_reads_the_overlay(self, two_orgs, term):
        nobody = two_orgs.nobody(two_orgs.a.organization)
        assert nobody.get(self.URL).json() == [term]
        assert nobody.get(f"{self.URL}{term['id']}/").status_code == 200

    def test_create_and_remove_are_audited(self, two_orgs, term):
        created = AuditLog.objects.get(action="settings.terminology.created")
        assert created.actor_id == two_orgs.a.user.pk
        assert created.object_id == uuid.UUID(term["id"])
        assert created.organization_id == two_orgs.a.organization.pk
        assert two_orgs.a.client.delete(f"{self.URL}{term['id']}/").status_code == 204
        removed = AuditLog.objects.get(action="settings.terminology.deactivated")
        assert removed.object_id == uuid.UUID(term["id"])
        assert removed.changes["before"]["is_active"] is True
        assert removed.changes["after"]["is_active"] is False

    def test_update(self, two_orgs, term):
        response = two_orgs.a.client.patch(f"{self.URL}{term['id']}/", {"text_en": "Depots"}, format="json")
        assert response.status_code == 200
        assert response.json() == {**term, "text_en": "Depots"}
        entry = AuditLog.objects.get(action="settings.terminology.updated")
        assert entry.changes == {"before": {"text_en": "Stores"}, "after": {"text_en": "Depots"}}

    def test_remove_then_add_again(self, two_orgs, term):
        assert two_orgs.a.client.delete(f"{self.URL}{term['id']}/").status_code == 204
        assert two_orgs.a.client.get(self.URL).json() == []
        assert TerminologyOverride.objects.get().is_active is False  # soft delete
        again = two_orgs.a.client.post(self.URL, {**self.BODY, "text_en": "Godowns"}, format="json")
        assert again.status_code == 201
        assert again.json()["id"] == term["id"]

    def test_the_same_key_twice_is_409(self, two_orgs, term):
        assert two_orgs.a.client.post(self.URL, self.BODY, format="json").status_code == 409

    @pytest.mark.parametrize(
        "body", [{}, {"key": "menu:x"}, {"key": "menu:x", "text_en": "  "}, {"key": "has space", "text_en": "x"}]
    )
    def test_invalid_input_is_400(self, two_orgs, body):
        assert two_orgs.a.client.post(self.URL, body, format="json").status_code == 400

    def test_emptying_both_texts_is_400(self, two_orgs, term):
        response = two_orgs.a.client.patch(f"{self.URL}{term['id']}/", {"text_en": "", "text_bn": ""}, format="json")
        assert response.status_code == 400

    def test_no_permission_is_403(self, two_orgs, term):
        client = viewer(two_orgs)
        assert client.post(self.URL, self.BODY, format="json").status_code == 403
        assert client.patch(f"{self.URL}{term['id']}/", {"text_en": "x"}, format="json").status_code == 403
        assert client.delete(f"{self.URL}{term['id']}/").status_code == 403

    def test_unit_scope_is_403(self, unit_manager, term):
        assert unit_manager.post(self.URL, {**self.BODY, "key": "menu:items"}, format="json").status_code == 403
        assert unit_manager.patch(f"{self.URL}{term['id']}/", {"text_en": "x"}, format="json").status_code == 403
        assert unit_manager.delete(f"{self.URL}{term['id']}/").status_code == 403

    def test_other_organization_is_404(self, two_orgs, term):
        url = f"{self.URL}{term['id']}/"
        assert two_orgs.b.client.get(self.URL).json() == []
        assert two_orgs.b.client.get(url).status_code == 404
        assert two_orgs.b.client.patch(url, {"text_en": "x"}, format="json").status_code == 404
        assert two_orgs.b.client.delete(url).status_code == 404


# ---------------------------------------------------------------- /number-series/
class TestNumberSeries:
    URL = f"{API}/number-series/"
    BODY = {"doc_type": "requisition", "prefix": "REQ"}

    @pytest.fixture
    def series(self, two_orgs):
        response = two_orgs.a.client.post(self.URL, self.BODY, format="json")
        assert response.status_code == 201, response.content
        return response.json()

    def test_create_uses_the_default_pattern(self, series):
        assert series["pattern"] == "{PREFIX}-{YYYY}-{SEQ:6}"
        assert series["next_value"] == 1
        assert series["fiscal_year"]

    def test_create_is_audited(self, two_orgs, series):
        entry = AuditLog.objects.get(action="settings.number_series.created")
        assert entry.actor_id == two_orgs.a.user.pk
        assert entry.object_id == uuid.UUID(series["id"])
        assert entry.organization_id == two_orgs.a.organization.pk

    def test_list_and_retrieve(self, two_orgs, series):
        client = viewer(two_orgs)
        assert client.get(self.URL).json()["results"] == [series]
        assert client.get(f"{self.URL}{series['id']}/").json() == series

    def test_change_prefix_and_pattern_but_not_the_counter(self, two_orgs, series):
        body = {"prefix": "PR", "pattern": "{PREFIX}/{FY}/{SEQ:4}", "next_value": 999, "doc_type": "other"}
        response = two_orgs.a.client.patch(f"{self.URL}{series['id']}/", body, format="json")
        assert response.status_code == 200
        assert response.json() == {**series, "prefix": "PR", "pattern": "{PREFIX}/{FY}/{SEQ:4}"}
        assert AuditLog.objects.filter(action="settings.number_series.updated").count() == 1

    def test_reset_and_digits_are_set_and_returned(self, two_orgs, series):
        assert (series["reset"], series["digits"], series["warehouse"]) == ("FISCAL_YEAR", "latin", None)
        body = {"pattern": "{YYYY}{MM}-{###}", "reset": "MONTH", "digits": "bangla"}
        response = two_orgs.a.client.patch(f"{self.URL}{series['id']}/", body, format="json")
        assert response.status_code == 200, response.content
        changed = response.json()
        assert (changed["reset"], changed["digits"], changed["pattern"]) == ("MONTH", "bangla", body["pattern"])

    @pytest.mark.parametrize("body", [{"reset": "WEEK"}, {"digits": "roman"}, {"reset": "MONTH"}])
    def test_a_reset_or_digits_that_cannot_be_is_400(self, two_orgs, series, body):
        response = two_orgs.a.client.patch(f"{self.URL}{series['id']}/", body, format="json")
        assert response.status_code == 400

    def test_a_second_series_for_the_type_is_409(self, two_orgs, series):
        assert two_orgs.a.client.post(self.URL, self.BODY, format="json").status_code == 409

    @pytest.mark.parametrize(
        "body",
        [
            {"doc_type": "requisition"},
            {"doc_type": "Bad Type", "prefix": "REQ"},
            {"doc_type": "grn", "prefix": "lower case"},
            {"doc_type": "grn", "prefix": "GRN", "pattern": "{PREFIX}-{SEQ:6}"},
        ],
    )
    def test_invalid_input_is_400(self, two_orgs, body):
        assert two_orgs.a.client.post(self.URL, body, format="json").status_code == 400
        assert not NumberSeries.objects.exists()

    @pytest.mark.parametrize("body", [{"prefix": "no way"}, {"pattern": "{NOPE}"}])
    def test_invalid_change_is_400(self, two_orgs, series, body):
        assert two_orgs.a.client.patch(f"{self.URL}{series['id']}/", body, format="json").status_code == 400

    def test_no_permission_is_403(self, two_orgs, series):
        nobody = two_orgs.nobody(two_orgs.a.organization)
        assert nobody.get(self.URL).status_code == 403
        client = viewer(two_orgs)
        assert client.post(self.URL, {"doc_type": "grn", "prefix": "GRN"}, format="json").status_code == 403
        assert client.patch(f"{self.URL}{series['id']}/", {"prefix": "X"}, format="json").status_code == 403

    def test_unit_scope_is_403(self, unit_manager, series):
        assert unit_manager.post(self.URL, {"doc_type": "grn", "prefix": "GRN"}, format="json").status_code == 403
        assert unit_manager.patch(f"{self.URL}{series['id']}/", {"prefix": "X"}, format="json").status_code == 403

    def test_other_organization_is_404(self, two_orgs, series):
        url = f"{self.URL}{series['id']}/"
        assert two_orgs.b.client.get(self.URL).json()["results"] == []
        assert two_orgs.b.client.get(url).status_code == 404
        assert two_orgs.b.client.patch(url, {"prefix": "X"}, format="json").status_code == 404

    def test_unknown_id_is_404(self, two_orgs):
        assert two_orgs.a.client.get(f"{self.URL}{uuid.uuid4()}/").status_code == 404
