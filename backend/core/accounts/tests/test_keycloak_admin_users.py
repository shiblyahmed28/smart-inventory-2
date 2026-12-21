"""User-administration calls of the HTTP adapter against a stub of the Admin API."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from core.accounts.adapters.keycloak_admin import HttpKeycloakAdmin, KeycloakAdminError, KeycloakNewUser


class Admin(BaseHTTPRequestHandler):
    requests: list[tuple[str, str, Any]] = []
    tokens = 0
    fail: list[int] = []  # statuses to answer with before behaving, one per request to /admin
    expire_first_token = False
    forwarded: list[dict[str, str | None]] = []

    def _reply(self, status, payload=None, headers=None):
        self.send_response(status)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if payload is not None:
            self.wfile.write(json.dumps(payload).encode())

    def _handle(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode() if length else ""
        if self.path.endswith("/openid-connect/token"):
            Admin.tokens += 1
            return self._reply(200, {"access_token": f"t{Admin.tokens}", "expires_in": 300})
        token = self.headers["Authorization"]
        if Admin.expire_first_token and token == "Bearer t1":
            return self._reply(401, {})
        body = json.loads(raw) if raw else None
        Admin.forwarded.append(
            {k: self.headers.get(k) for k in ("X-Forwarded-Proto", "X-Forwarded-Host", "X-Forwarded-Port")}
        )
        Admin.requests.append((method, self.path, body))
        if Admin.fail:
            return self._reply(Admin.fail.pop(0), {"errorMessage": "User exists with same username"})
        if method == "POST" and self.path.endswith("/users"):
            return self._reply(201, headers={"Location": f"http://x/admin/realms/r/users/{'a1b2'}"})
        if method == "GET" and self.path.endswith("/sessions"):
            return self._reply(200, [{"id": "s1", "ipAddress": "10.0.0.1", "start": 5000, "lastAccess": 9000}])
        return self._reply(204)

    do_GET = lambda self: self._handle("GET")  # noqa: E731
    do_POST = lambda self: self._handle("POST")  # noqa: E731
    do_PUT = lambda self: self._handle("PUT")  # noqa: E731
    do_DELETE = lambda self: self._handle("DELETE")  # noqa: E731

    def log_message(self, *args):
        pass


@pytest.fixture
def adapter(settings):
    Admin.requests, Admin.tokens, Admin.fail, Admin.expire_first_token, Admin.forwarded = [], 0, [], False, []
    server = HTTPServer(("127.0.0.1", 0), Admin)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings.KEYCLOAK_URL = f"http://127.0.0.1:{server.server_port}/auth"
    settings.KEYCLOAK_ADMIN_CLIENT_SECRET = "client-secret-for-tests"
    yield HttpKeycloakAdmin(timeout=2)
    server.shutdown()


def paths():
    return [(m, p.split("/realms/smart-inventory")[1]) for m, p, _ in Admin.requests]


def test_create_user_returns_the_id_and_sends_a_temporary_password_only_when_given(adapter):
    assert adapter.create_user(KeycloakNewUser("rahim", "r@x.test", "Abdur", "Rahim")) == "a1b2"
    body = Admin.requests[0][2]
    assert body["username"] == "rahim" and body["enabled"] is True and "credentials" not in body
    adapter.create_user(KeycloakNewUser("chief", "c@x.test", "Chief", "Admin", temporary_password="Tmp-pass-1A!"))
    assert Admin.requests[1][2]["credentials"] == [{"type": "password", "value": "Tmp-pass-1A!", "temporary": True}]


def test_update_enable_disable_actions_sessions_logout_and_delete(adapter):
    adapter.update_user("a1b2", email="n@x.test", first_name="N", last_name="M")
    adapter.set_enabled("a1b2", False)
    adapter.send_actions_email("a1b2", ["UPDATE_PASSWORD"])
    adapter.require_totp("a1b2")
    sessions = adapter.list_sessions("a1b2")
    adapter.logout_user("a1b2")
    assert adapter.delete_user_by_id("a1b2") is True
    assert paths() == [
        ("PUT", "/users/a1b2"), ("PUT", "/users/a1b2"), ("PUT", "/users/a1b2/execute-actions-email"),
        ("PUT", "/users/a1b2/execute-actions-email"), ("GET", "/users/a1b2/sessions"),
        ("POST", "/users/a1b2/logout"), ("DELETE", "/users/a1b2"),
    ]  # fmt: skip
    assert Admin.requests[1][2] == {"enabled": False}
    assert Admin.requests[2][2] == ["UPDATE_PASSWORD"] and Admin.requests[3][2] == ["CONFIGURE_TOTP"]
    assert (sessions[0].id, sessions[0].ip_address, sessions[0].started_at) == ("s1", "10.0.0.1", 5)


def test_the_token_is_cached_across_calls(adapter):
    adapter.set_enabled("a1b2", True)
    adapter.set_enabled("a1b2", False)
    assert Admin.tokens == 1


def test_an_expired_token_is_renewed_once(adapter):
    Admin.expire_first_token = True
    adapter.set_enabled("a1b2", True)
    assert Admin.tokens == 2 and len(Admin.requests) == 1


def test_transient_errors_are_retried_but_client_errors_are_not(adapter):
    Admin.fail = [503, 502]
    adapter.logout_user("a1b2")
    assert len(Admin.requests) == 3
    Admin.requests.clear()
    Admin.fail = [409]
    with pytest.raises(KeycloakAdminError) as error:
        adapter.create_user(KeycloakNewUser("rahim", "r@x.test", "A", "R"))
    assert error.value.status == 409 and len(Admin.requests) == 1  # a conflict is final
    assert "client-secret-for-tests" not in str(error.value)


def test_giving_up_after_the_retries(adapter):
    Admin.fail = [503, 503, 503, 503]
    with pytest.raises(KeycloakAdminError) as error:
        adapter.logout_user("a1b2")
    assert error.value.status == 503 and len(Admin.requests) == 3


def test_deleting_an_unknown_user_is_false(adapter):
    Admin.fail = [404]
    assert adapter.delete_user_by_id("gone") is False


def test_calls_carry_the_public_address_so_e_mail_links_do_not_point_to_the_internal_host(adapter, settings):
    settings.KEYCLOAK_PUBLIC_URL = "http://localhost:18080/auth"
    adapter.set_enabled("a1b2", False)
    assert Admin.forwarded[-1] == {
        "X-Forwarded-Proto": "http",
        "X-Forwarded-Host": "localhost:18080",
        "X-Forwarded-Port": "18080",
    }
    settings.KEYCLOAK_PUBLIC_URL = "https://inventory.example.test/auth"  # default port: no ":443" in the host
    adapter.set_enabled("a1b2", False)
    assert Admin.forwarded[-1] == {
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "inventory.example.test",
        "X-Forwarded-Port": "443",
    }
