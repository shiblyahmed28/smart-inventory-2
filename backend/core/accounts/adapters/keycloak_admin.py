"""Keycloak Admin API behind an adapter (AGENTS.md: external systems sit behind an interface with a mock).

User administration (1.2): create, update, enable/disable, execute-actions e-mails (reset password, TOTP), list
sessions and log a user out. `ensure_user`/`delete_user` by name remain for `seed_demo`. Keycloak owns passwords: the
only password this adapter ever sends is the one-time temporary one of `create_super_admin` (UPDATE_PASSWORD forced),
and no method returns or logs one. Chosen by `settings.ADAPTERS["keycloak_admin"]`: `mock` (default, in memory;
tests) or `http` (the dev stack).
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from django.conf import settings

from core.common.adapters import Adapter, registry


def _forwarded_headers() -> dict[str, str]:
    """Tell Keycloak which public address the browser uses, so the links in its e-mails (set password, verify) point to
    `KEYCLOAK_PUBLIC_URL` and not to the internal `keycloak:8080` the backend calls. Keycloak runs with
    `KC_PROXY_HEADERS=xforwarded`, so it builds links from these headers."""
    public = urllib.parse.urlparse(settings.KEYCLOAK_PUBLIC_URL)
    if not public.hostname:
        return {}
    default_port = 443 if public.scheme == "https" else 80
    port = public.port or default_port
    host = public.hostname if port == default_port else f"{public.hostname}:{port}"
    return {"X-Forwarded-Proto": public.scheme, "X-Forwarded-Host": host, "X-Forwarded-Port": str(port)}


class KeycloakAdminError(RuntimeError):
    """The Admin API refused or could not be reached. The message never contains a secret."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status  # HTTP status from Keycloak (409 = already exists), None when unreachable


@dataclass(frozen=True)
class KeycloakUserSpec:
    username: str
    email: str
    first_name: str
    last_name: str
    password: str  # write-only: never logged, never read back


@dataclass(frozen=True)
class KeycloakNewUser:
    """A user to create. No password: the person sets one through the e-mail link, except the bootstrap super admin
    who gets `temporary_password` (printed once by the command, never stored or logged)."""

    username: str
    email: str
    first_name: str
    last_name: str
    enabled: bool = True
    temporary_password: str = ""


@dataclass(frozen=True)
class KeycloakSession:
    id: str
    ip_address: str
    started_at: int  # epoch seconds
    last_access_at: int


def _reason(exc: urllib.error.HTTPError) -> str:
    """Keycloak's `errorMessage` (e.g. "User exists with same email"); never contains what we sent."""
    try:
        body = json.loads(exc.read() or b"{}")
        message = body.get("errorMessage") or body.get("error_description") or body.get("error")
    except (ValueError, AttributeError):
        return ""
    return f": {str(message)[:200]}" if message else ""


class KeycloakAdminAdapter(Adapter):
    # ---- user administration (1.2). `user_id` is the Keycloak id, which is the `sub` of the user's tokens.
    def create_user(self, user: KeycloakNewUser) -> str:
        """Create the user, return the Keycloak id. A duplicate raises `KeycloakAdminError(status=409)`."""
        raise NotImplementedError

    def update_user(self, user_id: str, *, email: str, first_name: str, last_name: str) -> None:
        raise NotImplementedError

    def set_enabled(self, user_id: str, enabled: bool) -> None:
        raise NotImplementedError

    def send_actions_email(self, user_id: str, actions: list[str]) -> None:
        """Keycloak e-mails the user a link to do `actions` (e.g. `UPDATE_PASSWORD`, `CONFIGURE_TOTP`)."""
        raise NotImplementedError

    def require_totp(self, user_id: str) -> None:
        """The user must configure an authenticator at the next sign-in."""
        raise NotImplementedError

    def list_sessions(self, user_id: str) -> list[KeycloakSession]:
        raise NotImplementedError

    def logout_user(self, user_id: str) -> None:
        """End every session of the user."""
        raise NotImplementedError

    def logout_session(self, session_id: str) -> None:
        """End one session (`sid`). A session that no longer exists is not an error."""
        raise NotImplementedError

    def delete_user_by_id(self, user_id: str) -> bool:
        """Compensation when the local insert fails after the Keycloak user was created."""
        raise NotImplementedError

    # ---- seeding
    def find_user_id(self, username: str) -> str | None:
        """The Keycloak id (= token `sub`) of an existing user, or None."""
        raise NotImplementedError

    def ensure_user(self, spec: KeycloakUserSpec) -> bool:
        """Create the user (with the password) if missing; an existing user is left as it is. True when created."""
        raise NotImplementedError

    def delete_user(self, username: str) -> bool:
        """Delete the user. True when it existed."""
        raise NotImplementedError


class MockKeycloakAdmin(KeycloakAdminAdapter):
    """In memory, shared by all instances so a test can look at what a seeder did."""

    users: dict[str, KeycloakUserSpec] = {}
    accounts: dict[str, dict[str, Any]] = {}  # Keycloak id -> record (no password kept)
    calls: list[tuple[str, tuple[Any, ...]]] = []  # what was asked, in order; `create_user` records the name only
    fail_next: dict[str, Exception] = {}  # method name -> error to raise once (tests)

    @classmethod
    def clear(cls) -> None:
        cls.users.clear()
        cls.accounts.clear()
        cls.calls.clear()
        cls.fail_next.clear()

    def _record(self, method: str, *args: Any) -> None:
        self.calls.append((method, args))
        error = self.fail_next.pop(method, None)
        if error is not None:
            raise error

    def find_user_id(self, username: str) -> str | None:
        return f"mock-{username}" if username in self.users else None

    def create_user(self, user: KeycloakNewUser) -> str:
        self._record("create_user", user.username)
        for record in self.accounts.values():
            if record["username"] == user.username.lower() or (user.email and record["email"] == user.email.lower()):
                raise KeycloakAdminError(
                    "Keycloak POST /users answered 409: User exists with same username", status=409
                )
        user_id = f"kc-{len(self.accounts) + 1:04d}-{user.username}"
        self.accounts[user_id] = {
            "username": user.username.lower(),
            "email": user.email.lower(),
            "first_name": user.first_name,
            "last_name": user.last_name,
            "enabled": user.enabled,
            "temporary": bool(user.temporary_password),
            "sessions": 0,
        }
        return user_id

    def _account(self, user_id: str) -> dict[str, Any]:
        if user_id not in self.accounts:
            raise KeycloakAdminError("Keycloak answered 404: User not found", status=404)
        return self.accounts[user_id]

    def update_user(self, user_id: str, *, email: str, first_name: str, last_name: str) -> None:
        self._record("update_user", user_id, email, first_name, last_name)
        self._account(user_id).update(email=email.lower(), first_name=first_name, last_name=last_name)

    def set_enabled(self, user_id: str, enabled: bool) -> None:
        self._record("set_enabled", user_id, enabled)
        self._account(user_id)["enabled"] = enabled

    def send_actions_email(self, user_id: str, actions: list[str]) -> None:
        self._record("send_actions_email", user_id, tuple(actions))
        self._account(user_id)

    def require_totp(self, user_id: str) -> None:
        self._record("require_totp", user_id)
        self._account(user_id)

    def list_sessions(self, user_id: str) -> list[KeycloakSession]:
        self._record("list_sessions", user_id)
        return [KeycloakSession(f"s{i}", "127.0.0.1", 0, 0) for i in range(self._account(user_id)["sessions"])]

    def logout_user(self, user_id: str) -> None:
        self._record("logout_user", user_id)
        self._account(user_id)["sessions"] = 0

    def logout_session(self, session_id: str) -> None:
        self._record("logout_session", session_id)

    def delete_user_by_id(self, user_id: str) -> bool:
        self._record("delete_user_by_id", user_id)
        return self.accounts.pop(user_id, None) is not None

    def ensure_user(self, spec: KeycloakUserSpec) -> bool:
        created = spec.username not in self.users
        self.users[spec.username] = spec
        return created

    def delete_user(self, username: str) -> bool:
        return self.users.pop(username, None) is not None


class HttpKeycloakAdmin(KeycloakAdminAdapter):
    """Real Admin API, authenticated as the `si-admin` service account (client credentials)."""

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout
        self.base = settings.KEYCLOAK_URL
        self.realm = settings.KEYCLOAK_REALM
        self._token = ""
        self._token_until = 0.0

    def _call(
        self, method: str, url: str, body: dict[str, Any] | None = None, form: dict[str, str] | None = None
    ) -> tuple[int, Any, Any]:
        headers = {"Accept": "application/json"}
        data: bytes | None = None
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        headers.update(_forwarded_headers())
        request = urllib.request.Request(url, data=data, headers=headers, method=method)  # noqa: S310  (configured URL)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                raw = response.read()
                return response.status, (json.loads(raw) if raw else None), response.headers
        except urllib.error.HTTPError as exc:
            raise KeycloakAdminError(
                f"Keycloak {method} {urllib.parse.urlparse(url).path} answered {exc.code}{_reason(exc)}",
                status=exc.code,
            ) from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise KeycloakAdminError(f"Keycloak is not reachable: {exc}") from None

    RETRIES = 2  # extra attempts for a transient failure (unreachable, 502/503/504); never for a 4xx

    def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None, *, query: dict[str, str] | None = None
    ) -> tuple[int, Any, Any]:
        """Authenticated Admin API call: logs in on demand, renews an expired token once, retries transient failures."""
        url = f"{self.base}/admin/realms/{self.realm}{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        refreshed = False
        for attempt in range(self.RETRIES + 1):
            self._login()
            try:
                return self._call(method, url, body)
            except KeycloakAdminError as exc:
                if exc.status == 401 and not refreshed:
                    refreshed, self._token, self._token_until = True, "", 0.0
                    continue
                transient = exc.status is None or exc.status in (502, 503, 504)
                if not transient or attempt == self.RETRIES:
                    raise
                time.sleep(0.2 * (attempt + 1))
        raise AssertionError("unreachable")  # pragma: no cover

    def _login(self) -> None:
        if self._token and time.monotonic() < self._token_until:
            return
        if not settings.KEYCLOAK_ADMIN_CLIENT_SECRET:
            raise KeycloakAdminError("KEYCLOAK_ADMIN_CLIENT_SECRET is not set in .env")
        _, payload, _ = self._call(
            "POST",
            f"{self.base}/realms/{self.realm}/protocol/openid-connect/token",
            form={
                "grant_type": "client_credentials",
                "client_id": settings.KEYCLOAK_ADMIN_CLIENT_ID,
                "client_secret": settings.KEYCLOAK_ADMIN_CLIENT_SECRET,
            },
        )
        self._token = str(payload["access_token"])
        self._token_until = time.monotonic() + max(int(payload.get("expires_in", 60)) - 15, 5)  # token cache

    def _find(self, username: str) -> str | None:
        query = urllib.parse.urlencode({"username": username, "exact": "true"})
        _, users, _ = self._call("GET", f"{self.base}/admin/realms/{self.realm}/users?{query}")
        return str(users[0]["id"]) if users else None

    def ensure_user(self, spec: KeycloakUserSpec) -> bool:
        self._login()
        if self._find(spec.username) is not None:
            return False  # keep what is there: the realm keeps a password history, and people may have changed theirs
        self._call(
            "POST",
            f"{self.base}/admin/realms/{self.realm}/users",
            body={
                "username": spec.username,
                "email": spec.email,
                "firstName": spec.first_name,
                "lastName": spec.last_name,
                "enabled": True,
                "emailVerified": True,
                "requiredActions": [],
                "credentials": [{"type": "password", "value": spec.password, "temporary": False}],
            },
        )
        return True

    def create_user(self, user: KeycloakNewUser) -> str:
        body: dict[str, Any] = {
            "username": user.username,
            "email": user.email,
            "firstName": user.first_name,
            "lastName": user.last_name,
            "enabled": user.enabled,
            "emailVerified": False,
        }
        if user.temporary_password:
            body["credentials"] = [{"type": "password", "value": user.temporary_password, "temporary": True}]
        _, _, headers = self._request("POST", "/users", body)
        location = str(headers.get("Location", ""))
        if not location:
            raise KeycloakAdminError("Keycloak did not return the id of the new user")
        return location.rsplit("/", 1)[1]

    def update_user(self, user_id: str, *, email: str, first_name: str, last_name: str) -> None:
        self._request("PUT", f"/users/{user_id}", {"email": email, "firstName": first_name, "lastName": last_name})

    def set_enabled(self, user_id: str, enabled: bool) -> None:
        self._request("PUT", f"/users/{user_id}", {"enabled": enabled})

    def send_actions_email(self, user_id: str, actions: list[str]) -> None:
        # The body is the list of actions; Keycloak mails the link itself. No password involved.
        self._request("PUT", f"/users/{user_id}/execute-actions-email", actions)  # type: ignore[arg-type]

    def require_totp(self, user_id: str) -> None:
        self.send_actions_email(user_id, ["CONFIGURE_TOTP"])

    def list_sessions(self, user_id: str) -> list[KeycloakSession]:
        _, sessions, _ = self._request("GET", f"/users/{user_id}/sessions")
        return [
            KeycloakSession(
                id=str(item["id"]),
                ip_address=str(item.get("ipAddress", "")),
                started_at=int(item.get("start", 0)) // 1000,
                last_access_at=int(item.get("lastAccess", 0)) // 1000,
            )
            for item in sessions or []
        ]

    def logout_user(self, user_id: str) -> None:
        self._request("POST", f"/users/{user_id}/logout")

    def logout_session(self, session_id: str) -> None:
        try:
            self._request("DELETE", f"/sessions/{urllib.parse.quote(session_id, safe='')}")
        except KeycloakAdminError as exc:
            if exc.status != 404:
                raise

    def find_user_id(self, username: str) -> str | None:
        self._login()
        return self._find(username)

    def delete_user_by_id(self, user_id: str) -> bool:
        try:
            self._request("DELETE", f"/users/{user_id}")
        except KeycloakAdminError as exc:
            if exc.status == 404:
                return False
            raise
        return True

    def delete_user(self, username: str) -> bool:
        self._login()
        user_id = self._find(username)
        if user_id is None:
            return False
        self._call("DELETE", f"{self.base}/admin/realms/{self.realm}/users/{user_id}")
        return True


registry.register("keycloak_admin", "mock", MockKeycloakAdmin)
registry.register("keycloak_admin", "http", HttpKeycloakAdmin)
