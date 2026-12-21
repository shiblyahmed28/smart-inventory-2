"""Secret settings: ciphertext in PostgreSQL, never in the API, the audit log or the cache."""

from __future__ import annotations

import json
from typing import Any

import pytest
from cryptography.fernet import Fernet
from django.core.cache import cache
from django.db import connection

from core.audit.models import AuditLog
from core.common.exceptions import ServiceUnavailable
from core.settings_registry import registry, selectors, services
from core.settings_registry.registry import SettingDef, SettingType

pytestmark = pytest.mark.django_db

KEY = "testing.gateway_token"
PLAIN = "not-a-real-token-5512"


@pytest.fixture(autouse=True)
def secret_definition(settings):
    settings.FIELD_ENCRYPTION_KEYS = [Fernet.generate_key().decode()]
    registry.register(SettingDef(KEY, SettingType.TEXT, "", "Gateway token", "গেটওয়ে টোকেন", secret=True))
    yield
    registry.unregister(KEY)


def put(client, value):
    return client.put(f"/api/v1/settings/{KEY}/", {"value": value}, format="json")


def test_stored_encrypted(two_orgs):
    services.set_value(None, KEY, PLAIN, organization=two_orgs.a.organization)
    with connection.cursor() as cursor:
        cursor.execute("SELECT value, secret_value FROM settings_registry_settingvalue WHERE key = %s", [KEY])
        value, stored = cursor.fetchone()
    assert value is None
    assert stored and PLAIN not in stored
    assert selectors.get(KEY, org=two_orgs.a.organization) == PLAIN


def test_returned_masked_by_every_endpoint(two_orgs):
    response = put(two_orgs.a.client, PLAIN)
    assert response.status_code == 200
    bodies = [
        response.json(),
        two_orgs.a.client.get(f"/api/v1/settings/{KEY}/").json(),
        next(row for row in two_orgs.a.client.get("/api/v1/settings/").json() if row["key"] == KEY),
    ]
    for body in bodies:
        assert body["is_secret"] is True
        assert body["has_value"] is True
        assert body["value"] is None
        assert body["source"] == "ORGANIZATION"
        assert PLAIN not in json.dumps(body)


def test_unset_secret_says_so(two_orgs):
    body = two_orgs.a.client.get(f"/api/v1/settings/{KEY}/").json()
    assert (body["has_value"], body["value"], body["source"]) == (False, None, "DEFAULT")


def test_the_audit_log_never_holds_the_value(two_orgs):
    put(two_orgs.a.client, PLAIN)
    put(two_orgs.a.client, PLAIN + "-rotated")
    put(two_orgs.a.client, None)
    entries = AuditLog.objects.filter(action__startswith="settings.value.")
    assert entries.count() == 3
    assert PLAIN not in json.dumps([e.changes for e in entries])


def test_the_cache_never_holds_the_value(two_orgs, monkeypatch):
    written: list[object] = []
    original = cache.set

    def spy(key: str, value: object, *args: Any, **kwargs: Any) -> None:
        written.append(value)
        original(key, value, *args, **kwargs)

    monkeypatch.setattr(cache, "set", spy)
    services.set_value(None, KEY, PLAIN, organization=two_orgs.a.organization)
    selectors.get(KEY, org=two_orgs.a.organization)
    selectors.get("org.date_format", org=two_orgs.a.organization)  # fills the organization's cached values
    assert written
    assert PLAIN not in repr(written)


def test_an_empty_secret_is_400(two_orgs):
    assert put(two_orgs.a.client, "").status_code == 400


def test_without_an_encryption_key_nothing_is_stored(two_orgs, settings):
    settings.FIELD_ENCRYPTION_KEYS = []
    with pytest.raises(ServiceUnavailable):
        services.set_value(None, KEY, PLAIN, organization=two_orgs.a.organization)
    assert put(two_orgs.a.client, PLAIN).status_code == 503
