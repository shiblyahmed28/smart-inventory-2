"""Adapter pattern for every external system (SMTP, SMS, Keycloak Admin, printers, readers, LLM, ...).

Each integration defines an interface (subclass of `Adapter`) plus a `MockAdapter`; a setting chooses the
implementation, so the demo runs with everything mocked::

    registry.register("sms", "mock", MockSmsAdapter)
    sms = registry.get("sms")        # uses settings.ADAPTERS["sms"]
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class Adapter:
    """Marker base class for adapters."""

    kind: str = ""
    name: str = ""


class AdapterRegistry:
    def __init__(self) -> None:
        self._classes: dict[str, dict[str, type[Adapter]]] = {}

    def register(self, kind: str, name: str, cls: type[Adapter]) -> type[Adapter]:
        cls.kind, cls.name = kind, name
        self._classes.setdefault(kind, {})[name] = cls
        return cls

    def names(self, kind: str) -> list[str]:
        return sorted(self._classes.get(kind, {}))

    def get(self, kind: str, name: str | None = None, **kwargs: Any) -> Adapter:
        """Instance of the adapter chosen by `name` or by `settings.ADAPTERS[kind]` (default `mock`)."""
        chosen = name or settings.ADAPTERS.get(kind, "mock")
        try:
            cls = self._classes[kind][chosen]
        except KeyError:
            raise ImproperlyConfigured(
                f"No adapter '{chosen}' registered for '{kind}'. Available: {self.names(kind) or 'none'}."
            ) from None
        return cls(**kwargs)


registry = AdapterRegistry()
