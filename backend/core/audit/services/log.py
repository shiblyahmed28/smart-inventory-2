"""Writing audit entries. Every service that changes business data calls `record` inside its own transaction, so the
entry and the change commit or roll back together.

This module imports nothing from rbac or from other apps' services: any app can import it without a cycle.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Mapping
from typing import Any

from django.db import models

from core.common.context import get_request_id

from ..context import ClientInfo, client_info, client_var
from ..models import ActorType, AuditLog

MASK = "***"
_SECRET_NAME = re.compile(
    r"password|passwd|passphrase|secret|token|credential|authorization|api_?key|private_?key|(^|[_-])(key|otp|pin)$",
    re.IGNORECASE,
)


def mask(value: Any) -> Any:
    """A copy of `value` in which everything stored under a secret-looking name is replaced by `***`, at any depth."""
    if isinstance(value, Mapping):
        return {key: MASK if _SECRET_NAME.search(str(key)) else mask(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [mask(item) for item in value]
    return value


def snapshot(obj: models.Model, fields: Iterable[str]) -> dict[str, Any]:
    """The current values of `fields` (foreign keys as ids). Take one before a change and one after, then `diff`."""
    return {name: getattr(obj, obj._meta.get_field(name).attname) for name in fields}  # type: ignore[union-attr]


def diff(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """`{"before": {...}, "after": {...}}` with only the fields whose value changed."""
    changed = [name for name in {**before, **after} if before.get(name) != after.get(name)]
    return {
        "before": {name: before.get(name) for name in changed},
        "after": {name: after.get(name) for name in changed},
    }


def record(
    actor: Any,
    action: str,
    obj: models.Model,
    changes: Mapping[str, Any] | None = None,
    request: Any = None,
    *,
    organization: Any = None,
    org_unit_id: uuid.UUID | None = None,
) -> AuditLog:
    """Write one entry. `actor` None means the system (seeders, jobs, just-in-time provisioning).

    `organization` (an instance or id) defaults to the object's own `organization_id`; `org_unit_id` decides which
    unit-scoped readers see the entry. IP and user agent come from `request`, else from the current request context.
    """
    client = client_info(request) if request is not None else (client_var.get() or ClientInfo())
    organization_id = getattr(organization, "pk", organization) or getattr(obj, "organization_id", None)
    return AuditLog.objects.create(
        organization_id=organization_id,
        org_unit_id=org_unit_id,
        actor_id=getattr(actor, "pk", None),
        actor_type=ActorType.SYSTEM if actor is None else ActorType.USER,
        action=action,
        object_type=obj._meta.label_lower,
        object_id=obj.pk,
        object_repr=str(obj)[:300],
        changes=mask(dict(changes or {})),
        ip=client.ip,
        user_agent=client.user_agent,
        request_id=get_request_id()[:64],
    )
