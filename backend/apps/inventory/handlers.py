"""Event handlers of the inventory app."""

from __future__ import annotations

import uuid
from typing import Any

from core.organizations import selectors as organizations

from .services import defaults


def on_organization_created(*, organization_id: uuid.UUID, **_: Any) -> None:
    """A new organization gets the system statuses and the standard adjustment reasons at once."""
    organization = organizations.organization_by_id(organization_id)
    if organization is not None:
        defaults.ensure_defaults(organization)
