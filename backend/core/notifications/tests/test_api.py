"""Endpoints of the notifications app: 2xx, 403, 404, 400 for each."""

from __future__ import annotations

import json
import uuid

import pytest
from django.db import connection

from core.audit.models import AuditLog
from core.common.exceptions import ValidationFailed
from core.notifications import services
from core.notifications.adapters.email import MockEmailAdapter
from core.notifications.models import EmailConfiguration, Notification, NotificationDelivery, NotificationRule
from core.organizations.services import create_org_unit
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

API = "/api/v1"
RULES, EMAIL = "notifications.rule.manage", "settings.email.manage"


@pytest.fixture
def unit_admin(two_orgs):
    """Holds both administration permissions, but only for one organization unit."""
    organization = two_orgs.a.organization
    unit = create_org_unit(None, organization, {"code": "ONE", "name_en": "One", "type": "DEPARTMENT", "parent": None})
    user = two_orgs.new_user()
    grant(user, organization, [RULES, EMAIL], "ORG_UNIT", default_org_unit=unit.pk)
    return client_for(user, organization)


# ---------------------------------------------------------------- /notifications/
class TestMine:
    URL = f"{API}/notifications/"

    @pytest.fixture
    def mine(self, two_orgs):
        def build(user, organization, title):
            return Notification.objects.create(
                organization=organization,
                user=user,
                event_type="rbac.assignment.created",
                event_id=uuid.uuid4(),
                title=title,
                body="body",
            )

        other = two_orgs.new_user()
        grant(other, two_orgs.a.organization, [])
        return {
            "first": build(two_orgs.a.user, two_orgs.a.organization, "first"),
            "second": build(two_orgs.a.user, two_orgs.a.organization, "second"),
            "colleague": build(other, two_orgs.a.organization, "for a colleague"),
            "elsewhere": build(two_orgs.b.user, two_orgs.b.organization, "other organization"),
        }

    def test_list_shows_only_my_own(self, two_orgs, mine):
        titles = {row["title"] for row in two_orgs.a.client.get(self.URL).json()["results"]}
        assert titles == {"first", "second"}

    def test_unread_count_and_mark_read(self, two_orgs, mine):
        client = two_orgs.a.client
        assert client.get(f"{self.URL}unread-count/").json() == {"count": 2}
        response = client.post(f"{self.URL}{mine['first'].pk}/read/")
        assert response.status_code == 200
        assert response.json()["read_at"]
        assert client.post(f"{self.URL}{mine['first'].pk}/read/").json()["read_at"] == response.json()["read_at"]
        assert client.get(f"{self.URL}unread-count/").json() == {"count": 1}

    def test_mark_all_read_touches_only_mine(self, two_orgs, mine):
        assert two_orgs.a.client.post(f"{self.URL}read-all/").status_code == 204
        assert set(Notification.objects.filter(read_at__isnull=True).values_list("title", flat=True)) == {
            "for a colleague",
            "other organization",
        }

    @pytest.mark.parametrize("whose", ["colleague", "elsewhere"])
    def test_somebody_elses_is_404(self, two_orgs, mine, whose):
        assert two_orgs.a.client.post(f"{self.URL}{mine[whose].pk}/read/").status_code == 404

    def test_needs_no_permission_beyond_membership(self, two_orgs):
        assert two_orgs.nobody(two_orgs.a.organization).get(self.URL).status_code == 200

    def test_not_a_member_is_403(self, two_orgs):
        stranger = client_for(two_orgs.new_user(), two_orgs.a.organization)
        assert stranger.get(self.URL).status_code == 403


# ---------------------------------------------------------------- /event-types/
class TestEventTypes:
    URL = f"{API}/event-types/"

    def test_list(self, two_orgs):
        rows = {row["code"]: row for row in two_orgs.a.client.get(self.URL).json()}
        assert rows["audit.login.new_device"]["subject_only"] is True
        assert set(rows["rbac.assignment.created"]["templates"]) == {"en", "bn"}

    def test_no_permission_is_403(self, two_orgs):
        assert two_orgs.nobody(two_orgs.a.organization).get(self.URL).status_code == 403

    def test_unit_scope_is_403(self, unit_admin):
        assert unit_admin.get(self.URL).status_code == 403


# ---------------------------------------------------------------- /notification-rules/
class TestRules:
    URL = f"{API}/notification-rules/"
    BODY = {
        "event_type": "rbac.assignment.created",
        "name": "Tell the office",
        "channels": ["EMAIL"],
        "recipients": {"emails": ["office@example.invalid"]},
    }

    @pytest.fixture
    def rule(self, two_orgs):
        response = two_orgs.a.client.post(self.URL, self.BODY, format="json")
        assert response.status_code == 201, response.content
        return response.json()

    def test_create_list_retrieve(self, two_orgs, rule):
        assert rule["is_active"] is True
        assert two_orgs.a.client.get(self.URL).json()["results"] == [rule]
        assert two_orgs.a.client.get(f"{self.URL}{rule['id']}/").json() == rule

    def test_update_is_audited(self, two_orgs, rule):
        body = {"throttle_minutes": 30, "channels": ["IN_APP", "EMAIL"], "name": "Office"}
        response = two_orgs.a.client.patch(f"{self.URL}{rule['id']}/", body, format="json")
        assert response.status_code == 200
        assert response.json() == {**rule, **body, "channels": ["EMAIL", "IN_APP"]}
        assert AuditLog.objects.filter(action="notifications.rule.updated", actor_id=two_orgs.a.user.pk).count() == 1

    def test_delete_switches_it_off_and_reactivate_brings_it_back(self, two_orgs, rule):
        url = f"{self.URL}{rule['id']}/"
        assert two_orgs.a.client.delete(url).json()["is_active"] is False
        assert NotificationRule.objects.count() == 1
        assert two_orgs.a.client.post(f"{url}reactivate/").json()["is_active"] is True

    @pytest.mark.parametrize(
        "change",
        [
            {"event_type": "nothing.like.this"},
            {"channels": []},
            {"channels": ["PIGEON"]},
            {"recipients": {}},
            {"recipients": {"emails": ["not an address"]}},
            {"recipients": {"roles": ["NO_SUCH_ROLE"]}},
            {"recipients": {"users": ["not-a-uuid"]}},
            {"recipients": {"users": [str(uuid.uuid4())]}},
            {"recipients": {"astrologers": ["x"]}},
            {"recipients": {"emails": "office@example.invalid"}},
            {"event_type": "audit.login.new_device"},  # private: outside addresses are not allowed
            {"throttle_minutes": -1},
        ],
    )
    def test_invalid_input_is_400(self, two_orgs, change):
        response = two_orgs.a.client.post(self.URL, {**self.BODY, **change}, format="json")
        assert response.status_code == 400
        assert not NotificationRule.objects.exists()

    def test_invalid_change_is_400(self, two_orgs, rule):
        response = two_orgs.a.client.patch(f"{self.URL}{rule['id']}/", {"recipients": {}}, format="json")
        assert response.status_code == 400

    def test_a_member_of_another_organization_cannot_be_named(self, two_orgs):
        body = {**self.BODY, "recipients": {"users": [str(two_orgs.b.user.pk)]}}
        assert two_orgs.a.client.post(self.URL, body, format="json").status_code == 400

    def test_no_permission_is_403(self, two_orgs, rule):
        client = two_orgs.nobody(two_orgs.a.organization)
        assert client.get(self.URL).status_code == 403
        assert client.post(self.URL, self.BODY, format="json").status_code == 403
        assert client.delete(f"{self.URL}{rule['id']}/").status_code == 403

    def test_unit_scope_is_403(self, unit_admin, rule):
        url = f"{self.URL}{rule['id']}/"
        assert unit_admin.get(self.URL).status_code == 403
        assert unit_admin.post(self.URL, self.BODY, format="json").status_code == 403
        assert unit_admin.patch(url, {"name": "x"}, format="json").status_code == 403
        assert unit_admin.delete(url).status_code == 403
        assert unit_admin.post(f"{url}reactivate/").status_code == 403

    def test_other_organization_is_404(self, two_orgs, rule):
        url = f"{self.URL}{rule['id']}/"
        assert two_orgs.b.client.get(self.URL).json()["results"] == []
        assert two_orgs.b.client.get(url).status_code == 404
        assert two_orgs.b.client.patch(url, {"name": "x"}, format="json").status_code == 404
        assert two_orgs.b.client.delete(url).status_code == 404
        assert two_orgs.b.client.post(f"{url}reactivate/").status_code == 404


# ---------------------------------------------------------------- /notification-templates/
class TestTemplates:
    URL = f"{API}/notification-templates/"
    BODY = {
        "event_type": "rbac.assignment.created",
        "channel": "EMAIL",
        "language": "bn",
        "subject": "নতুন ভূমিকা",
        "body": "{{ user_name }} এখন {{ role_name_bn }}",
    }

    @pytest.fixture
    def template(self, two_orgs):
        response = two_orgs.a.client.post(self.URL, self.BODY, format="json")
        assert response.status_code == 201, response.content
        return response.json()

    def test_create_list_retrieve(self, two_orgs, template):
        assert two_orgs.a.client.get(self.URL).json()["results"] == [template]
        assert two_orgs.a.client.get(f"{self.URL}{template['id']}/").json() == template

    def test_update(self, two_orgs, template):
        response = two_orgs.a.client.patch(f"{self.URL}{template['id']}/", {"subject": "ভূমিকা"}, format="json")
        assert response.json() == {**template, "subject": "ভূমিকা"}

    def test_remove_then_add_again(self, two_orgs, template):
        assert two_orgs.a.client.delete(f"{self.URL}{template['id']}/").status_code == 204
        assert two_orgs.a.client.get(self.URL).json()["results"] == []
        again = two_orgs.a.client.post(self.URL, self.BODY, format="json")
        assert (again.status_code, again.json()["id"]) == (201, template["id"])

    def test_the_same_wording_slot_twice_is_409(self, two_orgs, template):
        assert two_orgs.a.client.post(self.URL, self.BODY, format="json").status_code == 409

    @pytest.mark.parametrize(
        "change",
        [
            {"body": "{% load static %}"},
            {"subject": "{{ x|safe }}"},
            {"event_type": "no.such.event"},
            {"language": "fr"},
        ],
    )
    def test_invalid_input_is_400(self, two_orgs, change):
        assert two_orgs.a.client.post(self.URL, {**self.BODY, **change}, format="json").status_code == 400

    def test_no_permission_is_403(self, two_orgs):
        assert two_orgs.nobody(two_orgs.a.organization).post(self.URL, self.BODY, format="json").status_code == 403

    def test_unit_scope_is_403(self, unit_admin, template):
        assert unit_admin.get(self.URL).status_code == 403
        assert unit_admin.delete(f"{self.URL}{template['id']}/").status_code == 403

    def test_other_organization_is_404(self, two_orgs, template):
        url = f"{self.URL}{template['id']}/"
        assert two_orgs.b.client.get(url).status_code == 404
        assert two_orgs.b.client.patch(url, {"subject": "x"}, format="json").status_code == 404
        assert two_orgs.b.client.delete(url).status_code == 404


class TestTemplatePreview:
    URL = f"{API}/notification-templates/preview/"
    BODY = {
        "event_type": "rbac.assignment.created",
        "subject": "Hi {{ user_name }}",
        "body": "Role: {{ role_name_en }}",
    }

    def test_variables_are_shown_by_name_and_nothing_is_saved(self, two_orgs):
        response = two_orgs.a.client.post(self.URL, self.BODY, format="json")
        assert response.json() == {"subject": "Hi [user_name]", "body": "Role: [role_name_en]"}
        assert not two_orgs.a.client.get(f"{API}/notification-templates/").json()["results"]

    @pytest.mark.parametrize(
        "change", [{"body": "{% load static %}"}, {"event_type": "no.such.event"}, {"subject": ""}]
    )
    def test_invalid_input_is_400(self, two_orgs, change):
        assert two_orgs.a.client.post(self.URL, {**self.BODY, **change}, format="json").status_code == 400

    def test_no_permission_is_403(self, two_orgs):
        assert two_orgs.nobody(two_orgs.a.organization).post(self.URL, self.BODY, format="json").status_code == 403

    def test_unit_scope_is_403(self, unit_admin):
        assert unit_admin.post(self.URL, self.BODY, format="json").status_code == 403


# ---------------------------------------------------------------- /notification-deliveries/
class TestDeliveries:
    URL = f"{API}/notification-deliveries/"

    @pytest.fixture
    def delivery(self, two_orgs):
        return NotificationDelivery.objects.create(
            organization=two_orgs.a.organization,
            event_type="rbac.assignment.created",
            event_id=uuid.uuid4(),
            channel="EMAIL",
            recipient="abul@example.invalid",
            subject="Role granted",
            body_text="private body",
            body_html="private body",
            status="FAILED",
            error="timeout",
        )

    def test_list_and_retrieve_without_message_bodies(self, two_orgs, delivery):
        rows = two_orgs.a.client.get(f"{self.URL}?status=FAILED").json()["results"]
        assert [row["error"] for row in rows] == ["timeout"]
        detail = two_orgs.a.client.get(f"{self.URL}{delivery.pk}/")
        assert detail.status_code == 200
        assert "private body" not in json.dumps(detail.json())

    def test_no_permission_is_403(self, two_orgs):
        assert two_orgs.nobody(two_orgs.a.organization).get(self.URL).status_code == 403

    def test_unit_scope_is_403(self, unit_admin):
        assert unit_admin.get(self.URL).status_code == 403

    def test_other_organization_is_404(self, two_orgs, delivery):
        assert two_orgs.b.client.get(f"{self.URL}{delivery.pk}/").status_code == 404

    def test_invalid_filter_is_400(self, two_orgs):
        assert two_orgs.a.client.get(f"{self.URL}?rule=not-a-uuid").status_code == 400


# ---------------------------------------------------------------- /email-config/
class TestEmailConfig:
    URL = f"{API}/email-config/"
    PASSWORD = "not-a-real-password-7731"
    BODY = {
        "host": "smtp.example.invalid",
        "port": 587,
        "security": "TLS",
        "username": "stores",
        "password": PASSWORD,
        "from_email": "stores@example.invalid",
    }

    def put(self, client, body):
        return client.put(self.URL, body, format="json")

    @pytest.fixture
    def saved(self, two_orgs):
        response = self.put(two_orgs.a.client, self.BODY)
        assert response.status_code == 200, response.content
        return response.json()

    def test_nothing_saved_yet(self, two_orgs):
        body = two_orgs.a.client.get(self.URL).json()
        assert body == {"configured": False, "has_password": False, "last_test_at": None}

    def test_the_password_is_stored_encrypted_and_never_returned(self, two_orgs, saved):
        for body in (saved, two_orgs.a.client.get(self.URL).json()):
            assert body["has_password"] is True
            assert "password" not in body
            assert self.PASSWORD not in json.dumps(body)
        with connection.cursor() as cursor:
            cursor.execute("SELECT password FROM notifications_emailconfiguration")
            stored = cursor.fetchone()[0]
        assert stored and self.PASSWORD not in stored
        assert services.smtp_config(two_orgs.a.organization.pk).password == self.PASSWORD

    def test_the_audit_log_never_holds_the_password(self, two_orgs, saved):
        changes = [e.changes for e in AuditLog.objects.filter(action="notifications.email_config.saved")]
        assert changes
        assert self.PASSWORD not in json.dumps(changes)

    def test_the_audit_entry_says_a_new_password_was_stored_without_masking_the_fact(self, two_orgs, saved):
        entry = AuditLog.objects.filter(action="notifications.email_config.saved").latest("at")
        assert entry.changes["smtp_login_replaced"] is True
        assert self.PASSWORD not in json.dumps(entry.changes)

    def test_leaving_the_password_out_keeps_it(self, two_orgs, saved):
        body = {k: v for k, v in self.BODY.items() if k != "password"}
        response = self.put(two_orgs.a.client, {**body, "from_name": "Central store"})
        assert (response.status_code, response.json()["has_password"]) == (200, True)

    @pytest.mark.parametrize(
        "change", [{"host": "smtp.elsewhere.invalid"}, {"port": 2525}, {"security": "NONE"}, {"username": "other"}]
    )
    def test_pointing_it_elsewhere_needs_the_password_again(self, two_orgs, saved, change):
        body = {k: v for k, v in {**self.BODY, **change}.items() if k != "password"}
        response = self.put(two_orgs.a.client, body)
        assert response.status_code == 400
        assert EmailConfiguration.objects.get().host == self.BODY["host"]

    def test_an_empty_password_removes_it(self, two_orgs, saved):
        assert self.put(two_orgs.a.client, {**self.BODY, "password": ""}).json()["has_password"] is False

    def test_without_an_encryption_key_a_password_is_503(self, two_orgs, settings):
        settings.FIELD_ENCRYPTION_KEYS = []
        assert self.put(two_orgs.a.client, self.BODY).status_code == 503
        assert not EmailConfiguration.objects.exists()

    def test_an_inactive_configuration_falls_back_to_the_environment(self, two_orgs, saved, settings):
        self.put(two_orgs.a.client, {**self.BODY, "is_active": False})
        assert services.smtp_config(two_orgs.a.organization.pk).host == settings.SMTP_FALLBACK["host"]

    def test_each_organization_has_its_own(self, two_orgs, saved):
        assert two_orgs.b.client.get(self.URL).json()["configured"] is False

    @pytest.mark.parametrize(
        "change", [{"port": 0}, {"security": "MAYBE"}, {"from_email": "nope"}, {"host": "a b"}, {"timeout": 999}]
    )
    def test_invalid_input_is_400(self, two_orgs, change):
        assert self.put(two_orgs.a.client, {**self.BODY, **change}).status_code == 400

    def test_no_permission_is_403(self, two_orgs):
        client = two_orgs.with_permissions(two_orgs.a.organization, [RULES])
        assert client.get(self.URL).status_code == 403
        assert self.put(client, self.BODY).status_code == 403
        assert client.post(f"{self.URL}test/", {}, format="json").status_code == 403

    def test_unit_scope_is_403(self, unit_admin):
        assert unit_admin.get(self.URL).status_code == 403
        assert self.put(unit_admin, self.BODY).status_code == 403
        assert unit_admin.post(f"{self.URL}test/", {}, format="json").status_code == 403

    def test_send_a_test_with_the_saved_settings(self, two_orgs, saved):
        response = two_orgs.a.client.post(f"{self.URL}test/", {"to": "me@example.invalid"}, format="json")
        assert response.json() == {"sent": True, "error": ""}
        assert MockEmailAdapter.outbox[-1].config.host == self.BODY["host"]
        assert EmailConfiguration.objects.get().last_test_status == "SENT"

    def test_a_failed_test_says_why(self, two_orgs, saved):
        MockEmailAdapter.failures = ["authentication_failed"]
        response = two_orgs.a.client.post(f"{self.URL}test/", {}, format="json")
        assert response.json() == {"sent": False, "error": "authentication_failed"}
        assert EmailConfiguration.objects.get().last_test_status == "FAILED"

    def test_no_address_to_send_to_is_refused(self, two_orgs):
        two_orgs.a.user.email = ""
        with pytest.raises(ValidationFailed):
            services.send_test_email(two_orgs.a.user, two_orgs.a.organization, "")

    def test_invalid_test_address_is_400(self, two_orgs):
        assert two_orgs.a.client.post(f"{self.URL}test/", {"to": "nope"}, format="json").status_code == 400
