"""Phase 1 review S5: production must not start with the mock Keycloak admin adapter."""

import importlib
import secrets
import sys

import pytest
from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured


def load_prod(monkeypatch, adapter):
    monkeypatch.setenv("DJANGO_DEBUG", "false")
    monkeypatch.setenv("ALLOWED_HOSTS", "inventory.example.org,a,b,c")
    monkeypatch.setenv("DJANGO_SECRET_KEY", secrets.token_urlsafe(48))
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "inventory.example.org,a,b,c")
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY", Fernet.generate_key().decode())
    if adapter is None:
        monkeypatch.delenv("KEYCLOAK_ADMIN_ADAPTER", raising=False)
    else:
        monkeypatch.setenv("KEYCLOAK_ADMIN_ADAPTER", adapter)
    for name in ("config.settings.prod", "config.settings.base"):
        sys.modules.pop(name, None)
    return importlib.import_module("config.settings.prod")


@pytest.mark.parametrize("adapter", [None, "mock"])
def test_production_refuses_the_mock_keycloak_admin_adapter(monkeypatch, adapter):
    try:
        with pytest.raises(ImproperlyConfigured, match="KEYCLOAK_ADMIN_ADAPTER"):
            load_prod(monkeypatch, adapter)
    finally:
        sys.modules.pop("config.settings.prod", None)
        sys.modules.pop("config.settings.base", None)


def test_production_accepts_the_http_adapter(monkeypatch):
    try:
        load_prod(monkeypatch, "http")
    finally:
        sys.modules.pop("config.settings.prod", None)
        sys.modules.pop("config.settings.base", None)
