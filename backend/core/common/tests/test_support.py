import logging

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from core.common import adapters, crypto, events
from core.common.tests.testapp.models import Widget
from core.organizations.tests.factories import make_org


# ---- events ---------------------------------------------------------------------------------------------
@pytest.mark.django_db(transaction=True)
def test_events_fire_only_after_commit():
    seen = []
    events.subscribe("thing.happened", lambda **p: seen.append(p))
    with transaction.atomic():
        events.publish("thing.happened", id=1)
        assert seen == []
    assert seen == [{"id": 1}]


@pytest.mark.django_db(transaction=True)
def test_events_dropped_on_rollback():
    seen = []
    events.subscribe("x", lambda **p: seen.append(p))
    with pytest.raises(RuntimeError), transaction.atomic():
        events.publish("x")
        raise RuntimeError
    assert seen == []


@pytest.mark.django_db(transaction=True)
def test_failing_handler_does_not_stop_others(caplog):
    seen = []

    def bad(**_):
        raise ValueError("boom")

    events.subscribe("e", bad)
    events.subscribe("e", lambda **p: seen.append(1))
    with caplog.at_level(logging.ERROR):
        events.publish("e")
    assert seen == [1] and "event handler failed" in caplog.text


# ---- crypto ---------------------------------------------------------------------------------------------
@pytest.mark.django_db
def test_encrypted_field_stores_ciphertext():
    from django.db import connection

    w = Widget.objects.create(name="s", organization=make_org("ORG-A"), secret="hunter2")
    with connection.cursor() as cur:
        cur.execute("SELECT secret FROM commontests_widget WHERE id = %s", [w.id])
        raw = cur.fetchone()[0]
    assert raw != "hunter2" and "hunter2" not in raw
    assert Widget.objects.get(pk=w.pk).secret == "hunter2"


def test_key_rotation(settings):
    from cryptography.fernet import Fernet

    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    settings.FIELD_ENCRYPTION_KEYS = [old]
    token = crypto.encrypt("v")
    settings.FIELD_ENCRYPTION_KEYS = [new, old]  # new key first, old kept for decryption
    assert crypto.decrypt(token) == "v"
    settings.FIELD_ENCRYPTION_KEYS = [new]
    with pytest.raises(ImproperlyConfigured):
        crypto.decrypt(token)


def test_missing_key_is_a_clear_error(settings):
    settings.FIELD_ENCRYPTION_KEYS = []
    with pytest.raises(ImproperlyConfigured, match="FIELD_ENCRYPTION_KEY"):
        crypto.encrypt("x")


# ---- adapters -------------------------------------------------------------------------------------------
def test_adapter_registry_chooses_by_setting(settings):
    reg = adapters.AdapterRegistry()

    class Mock(adapters.Adapter):
        pass

    class Real(adapters.Adapter):
        pass

    reg.register("sms", "mock", Mock)
    reg.register("sms", "gateway", Real)
    settings.ADAPTERS = {"sms": "mock"}
    assert isinstance(reg.get("sms"), Mock)
    settings.ADAPTERS = {"sms": "gateway"}
    assert isinstance(reg.get("sms"), Real)
    assert isinstance(reg.get("sms", "mock"), Mock)
    assert reg.names("sms") == ["gateway", "mock"]
    with pytest.raises(ImproperlyConfigured):
        reg.get("sms", "nope")
    with pytest.raises(ImproperlyConfigured):
        reg.get("unknown")
