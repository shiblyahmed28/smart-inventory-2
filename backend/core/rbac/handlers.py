"""Event handlers: anything that changes what a scope reaches invalidates the cached scopes of the organization."""

from __future__ import annotations

import uuid
from typing import Any

from . import selectors


def on_org_unit_changed(*, organization_id: uuid.UUID, **_: Any) -> None:
    selectors.bump_rbac_version(organization_id)
