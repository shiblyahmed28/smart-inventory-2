"""Keycloak user events (sign-ins, failures, sign-outs) behind an adapter.

`http` reads the Admin API with the same `si-admin` service account as the admin adapter (it holds `view-events`);
`mock` returns what a test put into `MockKeycloakEvents.events`. Chosen by `settings.ADAPTERS["keycloak_events"]`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from core.accounts.adapters.keycloak_admin import HttpKeycloakAdmin
from core.common.adapters import Adapter, registry

# What a person does with their login. CLIENT_LOGIN is left out on purpose: that is our own service account.
EVENT_TYPES = (
    "LOGIN", "LOGIN_ERROR", "LOGOUT", "LOGOUT_ERROR", "UPDATE_PASSWORD", "UPDATE_TOTP", "REMOVE_TOTP", "RESET_PASSWORD",
    "SEND_RESET_PASSWORD", "USER_DISABLED_BY_PERMANENT_LOCKOUT", "USER_DISABLED_BY_TEMPORARY_LOCKOUT",
)  # fmt: skip


@dataclass(frozen=True)
class KeycloakEvent:
    id: str
    type: str
    at: datetime
    user_id: str = ""  # the Keycloak id (= token `sub`); empty for a failed sign-in with an unknown name
    username: str = ""
    session_id: str = ""
    ip_address: str = ""
    user_agent: str = ""


class KeycloakEventsAdapter(Adapter):
    def fetch(self, since: datetime) -> list[KeycloakEvent]:
        """Every event of `EVENT_TYPES` at or after `since`. Raises `KeycloakAdminError` when Keycloak cannot answer."""
        raise NotImplementedError


class MockKeycloakEvents(KeycloakEventsAdapter):
    events: list[KeycloakEvent] = []

    @classmethod
    def clear(cls) -> None:
        cls.events.clear()

    def fetch(self, since: datetime) -> list[KeycloakEvent]:
        return [event for event in self.events if event.at >= since]


def parse_event(raw: dict[str, Any]) -> KeycloakEvent:
    details = raw.get("details") or {}
    millis = int(raw["time"])
    session_id = str(raw.get("sessionId") or "")
    # Keycloak 26 gives each stored event an id; the fallback is stable for the same event on every fetch.
    event_id = str(raw.get("id") or f"{millis}:{raw['type']}:{raw.get('userId', '')}:{session_id}")
    return KeycloakEvent(
        id=event_id[:128],
        type=str(raw["type"])[:64],
        at=datetime.fromtimestamp(millis / 1000, tz=UTC),
        user_id=str(raw.get("userId") or ""),
        username=str(details.get("username") or "")[:255],
        session_id=session_id[:128],
        ip_address=str(raw.get("ipAddress") or ""),
        user_agent=str(details.get("user_agent") or "")[:500],
    )


class HttpKeycloakEvents(KeycloakEventsAdapter):
    PAGE_SIZE = 200
    MAX_PAGES = 100

    def __init__(self) -> None:
        self.admin = HttpKeycloakAdmin()

    def fetch(self, since: datetime) -> list[KeycloakEvent]:
        found: list[KeycloakEvent] = []
        for page in range(self.MAX_PAGES):
            query = {
                "dateFrom": str(int(since.timestamp() * 1000)),
                "first": str(page * self.PAGE_SIZE),
                "max": str(self.PAGE_SIZE),
            }
            _, rows, _ = self.admin._request("GET", "/events", query=query)
            rows = rows or []
            found += [parse_event(row) for row in rows if row.get("type") in EVENT_TYPES]
            if len(rows) < self.PAGE_SIZE:
                break
        return [event for event in found if event.at >= since]


registry.register("keycloak_events", "mock", MockKeycloakEvents)
registry.register("keycloak_events", "http", HttpKeycloakEvents)
