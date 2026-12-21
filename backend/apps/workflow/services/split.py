"""A document whose lines need different approval chains spawns child documents (CR-105). The document's app says what
one of its lines looks like to the engine and how to make the child; no built-in document splits yet."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from typing import Any

from django.db import transaction

from core.accounts.models import User
from core.organizations.models import Organization

from .. import registry
from ..models import ApprovalInstance
from . import engine


def by_chain[Line](
    organization: Organization,
    document_type: str,
    lines: Sequence[Line],
    info_of: Callable[[Sequence[Line]], registry.DocumentInfo],
) -> list[list[Line]]:
    """The lines grouped by the chain each would go through, in the order first met."""
    groups: dict[Any, list[Line]] = {}
    for line in lines:
        chain = engine.match(organization, document_type, info_of([line]))
        groups.setdefault(chain.pk if chain else None, []).append(line)
    return list(groups.values())


@transaction.atomic
def spawn_children[Line](
    actor: User,
    organization: Organization,
    document_type: str,
    lines: Sequence[Line],
    info_of: Callable[[Sequence[Line]], registry.DocumentInfo],
    make_child: Callable[[Sequence[Line]], uuid.UUID],
) -> list[ApprovalInstance]:
    """The first group stays with the parent. Every other group goes to a child document that `make_child` creates
    (moving its lines) and whose approval starts here; all of it happens or none."""
    others = by_chain(organization, document_type, lines, info_of)[1:]
    return [engine.start(actor, organization, document_type, make_child(group)) for group in others]
