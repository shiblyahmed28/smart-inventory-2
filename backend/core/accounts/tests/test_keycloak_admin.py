"""The HTTP adapter against a tiny stub of the Keycloak endpoints it uses (no real Keycloak needed)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from core.accounts.adapters.keycloak_admin import (
    HttpKeycloakAdmin,
    KeycloakAdminError,
    KeycloakUserSpec,
    MockKeycloakAdmin,
)
from core.common.adapters import registry

SPEC = KeycloakUserSpec("orgadmin", "orgadmin@demo.invalid", "Orgadmin", "Organization Admin", "pw-for-tests-1A")


class Stub(BaseHTTPRequestHandler):
    users: dict[str, dict] = {}
    log: list[tuple[str, str, dict]] = []
    token_ok = True

    def _send(self, status, payload=None, headers=None):
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if payload is not None:
            self.wfile.write(json.dumps(payload).encode())

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode() if n else ""
        return raw

    def do_POST(self):
        raw = self._body()
        if self.path.endswith("/openid-connect/token"):
            if not self.token_ok:
                return self._send(401, {})
            self.log.append(("token", self.path, {"form": raw}))
            return self._send(200, {"access_token": "stub-token"})
        assert self.headers["Authorization"] == "Bearer stub-token"
        body = json.loads(raw)
        self.log.append(("create", self.path, body))
        self.users[body["username"]] = {"id": f"id-{body['username']}", **body}
        self._send(201)

    def do_GET(self):
        assert self.headers["Authorization"] == "Bearer stub-token"
        name = self.path.split("username=")[1].split("&")[0]
        self._send(200, [self.users[name]] if name in self.users else [])

    def do_DELETE(self):
        self.log.append(("delete", self.path, {}))
        self.users.pop(self.path.rsplit("/", 1)[1].removeprefix("id-"), None)
        self._send(204)

    def log_message(self, *args):
        pass


@pytest.fixture
def keycloak(settings):
    Stub.users, Stub.log, Stub.token_ok = {}, [], True
    server = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings.KEYCLOAK_URL = f"http://127.0.0.1:{server.server_port}/auth"
    settings.KEYCLOAK_ADMIN_CLIENT_SECRET = "client-secret-for-tests"
    yield Stub
    server.shutdown()


def test_creates_a_missing_user_with_a_permanent_password(keycloak):
    assert HttpKeycloakAdmin().ensure_user(SPEC) is True
    kinds = [k for k, _, _ in keycloak.log]
    assert kinds == ["token", "create"]
    form = keycloak.log[0][2]["form"]
    assert "grant_type=client_credentials" in form and "client_id=si-admin" in form
    create = keycloak.log[1][2]
    assert create["email"] == "orgadmin@demo.invalid" and create["enabled"] and create["requiredActions"] == []
    assert create["credentials"] == [{"type": "password", "value": SPEC.password, "temporary": False}]


def test_second_call_finds_the_user_and_changes_nothing(keycloak):
    HttpKeycloakAdmin().ensure_user(SPEC)
    keycloak.log.clear()
    assert HttpKeycloakAdmin().ensure_user(SPEC) is False
    assert [k for k, _, _ in keycloak.log] == ["token"]  # no create, no password change
    assert len(keycloak.users) == 1


def test_delete_user(keycloak):
    adapter = HttpKeycloakAdmin()
    assert adapter.delete_user("orgadmin") is False
    adapter.ensure_user(SPEC)
    assert adapter.delete_user("orgadmin") is True
    assert keycloak.users == {}


def test_failures_become_adapter_errors_without_leaking_secrets(keycloak):
    keycloak.token_ok = False
    with pytest.raises(KeycloakAdminError) as error:
        HttpKeycloakAdmin().ensure_user(SPEC)
    assert "401" in str(error.value)
    assert "client-secret-for-tests" not in str(error.value) and SPEC.password not in str(error.value)


def test_missing_client_secret_is_a_clear_error(settings):
    settings.KEYCLOAK_ADMIN_CLIENT_SECRET = ""
    with pytest.raises(KeycloakAdminError, match="KEYCLOAK_ADMIN_CLIENT_SECRET"):
        HttpKeycloakAdmin().ensure_user(SPEC)


def test_unreachable_keycloak_is_an_adapter_error(settings):
    settings.KEYCLOAK_URL = "http://127.0.0.1:9/auth"
    settings.KEYCLOAK_ADMIN_CLIENT_SECRET = "x"
    with pytest.raises(KeycloakAdminError, match="not reachable"):
        HttpKeycloakAdmin(timeout=1).ensure_user(SPEC)


def test_registry_chooses_the_adapter_by_setting(settings):
    settings.ADAPTERS = {**settings.ADAPTERS, "keycloak_admin": "mock"}
    assert isinstance(registry.get("keycloak_admin"), MockKeycloakAdmin)
    settings.ADAPTERS = {**settings.ADAPTERS, "keycloak_admin": "http"}
    assert isinstance(registry.get("keycloak_admin"), HttpKeycloakAdmin)
