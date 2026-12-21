"""Connects the domain event bus to the notification engine. Handlers only enqueue: the work happens in the worker."""

from __future__ import annotations

import uuid
from typing import Any

from core.common import events

from . import registry


def _handler_for(code: str) -> events.Handler:
    def enqueue(**payload: Any) -> None:
        if payload.get("organization_id") is None:  # rules belong to an organization
            return
        from .tasks import dispatch_event

        clean = {key: str(value) if isinstance(value, uuid.UUID) else value for key, value in payload.items()}
        dispatch_event.delay(code, str(uuid.uuid4()), clean)

    enqueue.__qualname__ = f"notifications.enqueue[{code}]"
    return enqueue


def _organization_created(**payload: Any) -> None:
    from core.organizations import selectors as organizations

    from .services import ensure_default_rules

    organization = organizations.organization_by_id(payload["organization_id"])
    if organization is not None:
        ensure_default_rules(organization)


_handlers: dict[str, events.Handler] = {}


def connect() -> None:
    """Subscribe to every registered event type. Safe to call again (e.g. after a test cleared the bus)."""
    for definition in registry.all_types():
        handler = _handlers.setdefault(definition.code, _handler_for(definition.code))
        events.subscribe(definition.code, handler)
    events.subscribe("organizations.organization.created", _organization_created)
