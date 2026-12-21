"""`record`, masking and diffs."""

import json
import uuid
from datetime import date
from typing import Any

import pytest
from django.db import transaction
from django.test import RequestFactory

from core.audit import services as audit
from core.audit.context import client_info
from core.audit.models import AuditLog
from core.organizations import services as org_services
from core.organizations.tests.factories import make_org

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "name",
    [
        "password",
        "new_password",
        "smtp_password",
        "client_secret",
        "secret",
        "access_token",
        "refresh_token",
        "api_key",
        "apiKey",
        "private_key",
        "webhook_key",
        "Authorization",
        "credentials",
        "otp",
        "sms_otp",
        "pin",
    ],
)
def test_secret_looking_fields_are_masked(name, user_factory):
    entry = audit.record(None, "test.changed", user_factory(), {"after": {name: "hunter2"}})
    assert entry.changes == {"after": {name: "***"}}


def test_masking_reaches_nested_dicts_and_lists(user_factory):
    changes: dict[str, Any] = {
        "before": {"smtp": {"host": "mail", "password": "a"}},
        "after": {"hooks": [{"url": "u", "token": "b"}]},
    }
    entry = audit.record(None, "test.changed", user_factory(), changes)
    stored = AuditLog.objects.get(pk=entry.pk).changes
    assert stored == {
        "before": {"smtp": {"host": "mail", "password": "***"}},
        "after": {"hooks": [{"url": "u", "token": "***"}]},
    }
    assert changes["before"]["smtp"]["password"] == "a"  # the caller's data is not touched


@pytest.mark.parametrize("name", ["name_en", "code", "owner_type", "shipping", "monkey", "email", "is_active"])
def test_ordinary_fields_are_not_masked(name):
    assert audit.mask({name: "visible"}) == {name: "visible"}


def test_diff_keeps_only_what_changed():
    assert audit.diff({"a": 1, "b": 2}, {"a": 1, "b": 3}) == {"before": {"b": 2}, "after": {"b": 3}}
    assert audit.diff({}, {"a": 1, "b": None}) == {"before": {"a": None}, "after": {"a": 1}}


def test_values_that_are_not_json_are_stored_as_text(user_factory):
    ref = uuid.uuid4()
    entry = audit.record(None, "test.changed", user_factory(), {"after": {"ref": ref, "day": date(2026, 7, 1)}})
    stored = AuditLog.objects.get(pk=entry.pk).changes
    assert json.loads(json.dumps(stored)) == {"after": {"ref": str(ref), "day": "2026-07-01"}}


def test_actor_and_actor_type(user_factory):
    user = user_factory()
    assert audit.record(user, "t", user).actor_type == "USER"
    system = audit.record(None, "t", user)
    assert (system.actor_type, system.actor_id) == ("SYSTEM", None)


def test_organization_comes_from_the_object_unless_given(user_factory):
    organization = make_org("AUD")
    unit = org_services.create_org_unit(None, organization, {"code": "U1", "name_en": "Unit"})
    assert audit.record(None, "t", unit).organization_id == organization.pk
    other = make_org("AUD2")
    assert audit.record(None, "t", unit, organization=other).organization_id == other.pk
    assert audit.record(None, "t", user_factory()).organization_id is None


def test_ip_and_user_agent_from_an_explicit_request(user_factory):
    request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="203.0.113.9", HTTP_USER_AGENT="Probe/1.0")
    entry = audit.record(None, "t", user_factory(), request=request)
    assert (entry.ip, entry.user_agent) == ("203.0.113.9", "Probe/1.0")


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        ({"HTTP_X_FORWARDED_FOR": "1.2.3.4, 203.0.113.9"}, "203.0.113.9"),  # the first entry is the client's claim
        ({"HTTP_X_FORWARDED_FOR": "garbage", "REMOTE_ADDR": "10.0.0.5"}, "10.0.0.5"),
        ({"REMOTE_ADDR": "2001:db8::1"}, "2001:db8::1"),
        ({"REMOTE_ADDR": ""}, None),
    ],
)
def test_client_address(meta, expected):
    request = RequestFactory().get("/")
    request.META.update(meta)
    assert client_info(request).ip == expected


def test_an_entry_rolls_back_with_the_change_it_describes(user_factory):
    organization = make_org("AUD")
    with pytest.raises(RuntimeError), transaction.atomic():
        org_services.create_org_unit(None, organization, {"code": "U1", "name_en": "Unit"})
        assert AuditLog.objects.filter(action="organizations.org_unit.created").exists()
        raise RuntimeError("the outer operation fails")
    assert not AuditLog.objects.filter(action="organizations.org_unit.created").exists()


def test_a_change_is_not_kept_when_its_audit_entry_cannot_be_written(monkeypatch):
    from core.organizations.models import OrgUnit

    organization = make_org("AUD")

    def broken(*args, **kwargs):
        raise RuntimeError("audit table unavailable")

    monkeypatch.setattr(audit, "record", broken)
    with pytest.raises(RuntimeError, match="audit table"):
        org_services.create_org_unit(None, organization, {"code": "U1", "name_en": "Unit"})
    assert not OrgUnit.objects.filter(organization=organization).exists()
