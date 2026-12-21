"""In-process domain events, dispatched only after the surrounding DB transaction commits.

An app never writes another app's models; it publishes an event and the other app subscribes (AGENTS.md).
Handlers must be idempotent and must not raise: a failing handler is logged and does not stop the others.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from django.db import transaction

logger = logging.getLogger(__name__)

Handler = Callable[..., None]
_subscribers: dict[str, list[Handler]] = defaultdict(list)


def subscribe(event: str, handler: Handler) -> Handler:
    """Register `handler(**payload)` for `event`. Safe to call twice with the same handler."""
    if handler not in _subscribers[event]:
        _subscribers[event].append(handler)
    return handler


def on(event: str) -> Callable[[Handler], Handler]:
    """Decorator form of `subscribe`."""

    def decorator(handler: Handler) -> Handler:
        return subscribe(event, handler)

    return decorator


def publish(event: str, **payload: Any) -> None:
    """Queue `event` to run after commit (immediately when no transaction is open)."""
    transaction.on_commit(lambda: _dispatch(event, payload))


def _dispatch(event: str, payload: dict[str, Any]) -> None:
    for handler in list(_subscribers.get(event, [])):
        try:
            handler(**payload)
        except Exception:
            logger.exception("event handler failed", extra={"event": event, "handler": handler.__qualname__})


def clear_subscribers() -> None:
    """Test helper."""
    _subscribers.clear()
