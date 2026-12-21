"""The kinds of document that can be approved. An app registers its own in `ready()`; the engine never imports the
app (D-080)."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from core.organizations.models import Organization
from core.settings_registry import registry as settings_registry


def always(organization: Organization, warehouse_id: uuid.UUID) -> bool:
    """No setting switches approval of this kind off."""
    return True


@dataclass(frozen=True)
class DocumentInfo:
    """What the engine needs to know about one document."""

    number: str
    title: str  # what an approver reads when the document has no number yet
    version: int
    open_for_approval: bool  # still a draft
    warehouse_id: uuid.UUID
    requester_id: uuid.UUID | None
    authors: frozenset[uuid.UUID] = field(default_factory=frozenset)
    value: Decimal | None = None  # None: not known, so a "value of at least" condition applies
    category_ids: frozenset[uuid.UUID] = field(default_factory=frozenset)
    org_unit_id: uuid.UUID | None = None  # of a request made for a unit: its approvers may act (see `by_org_unit`)
    extra_steps: tuple[uuid.UUID, ...] = ()  # roles that must also approve, one step each, after the chain
    # the largest "quantity asked / the warehouse's limit for that item" of any line; None: not known (CR-105)
    qty_ratio: Decimal | None = None


@dataclass(frozen=True)
class ResolveContext:
    """What a resolver is told about the document whose approvers it names."""

    organization: Organization
    document_type: str
    document_id: uuid.UUID | None  # None in a preview
    warehouse_id: uuid.UUID
    requester_id: uuid.UUID | None
    org_unit_id: uuid.UUID | None


@dataclass(frozen=True)
class Resolver:
    """A way of naming approvers that an app or an edition adds (CR-105). Whoever it names still has to hold the
    approve permission for the warehouse."""

    code: str
    name_en: str
    name_bn: str
    resolve: Callable[[ResolveContext], Iterable[uuid.UUID]]  # user ids


_resolvers: dict[str, Resolver] = {}


def register_resolver(resolver: Resolver) -> None:
    _resolvers[resolver.code] = resolver


def unregister_resolver(code: str) -> None:
    _resolvers.pop(code, None)


def resolver(code: str) -> Resolver | None:
    return _resolvers.get(code)


def resolvers() -> list[Resolver]:
    return [_resolvers[code] for code in sorted(_resolvers)]


Callback = Callable[[Any, Organization, uuid.UUID, str], None]  # actor, organization, document id, comment


@dataclass(frozen=True)
class DocumentType:
    code: str
    name_en: str
    name_bn: str
    approve_permission: str  # held for the document's warehouse by whoever acts
    submit_permission: str
    load: Callable[[Organization, uuid.UUID], DocumentInfo | None]  # locks the document until the transaction ends
    on_approved: Callback
    on_rejected: Callback
    on_returned: Callback
    link: Callable[[uuid.UUID], str]  # the document's screen in the web app
    # the document app's own switch, per warehouse
    required: Callable[[Organization, uuid.UUID], bool] = always
    by_org_unit: bool = False  # the approve permission may reach the document by its org unit, not only its store
    announces_outcome: bool = True  # False: the document app tells the requester itself
    default_step: bool = False  # create a one-step "whoever may approve it" chain the first time it is needed

    @property
    def optional_step_setting(self) -> str:
        return f"workflow.{self.code}.optional_first_step"

    @property
    def auto_approve_setting(self) -> str:
        return f"workflow.{self.code}.auto_approve_if_no_rule"


_types: dict[str, DocumentType] = {}


def register(definition: DocumentType) -> None:
    _types[definition.code] = definition
    settings_registry.register(
        settings_registry.SettingDef(
            definition.optional_step_setting,
            settings_registry.SettingType.BOOL,
            True,
            f"Use the optional first approval step: {definition.name_en}",
            f"ঐচ্ছিক প্রথম অনুমোদন ধাপ ব্যবহার: {definition.name_bn}",
            levels=frozenset(
                {
                    settings_registry.Level.SYSTEM,
                    settings_registry.Level.ORGANIZATION,
                    settings_registry.Level.WAREHOUSE,
                }
            ),
        )
    )
    settings_registry.register(
        settings_registry.SettingDef(
            definition.auto_approve_setting,
            settings_registry.SettingType.BOOL,
            False,
            f"Approve at once when no approval chain matches: {definition.name_en}",
            f"কোনো অনুমোদন ধাপ না মিললে সঙ্গে সঙ্গে অনুমোদন: {definition.name_bn}",
            levels=frozenset({settings_registry.Level.SYSTEM, settings_registry.Level.ORGANIZATION}),
        )
    )


def get(code: str) -> DocumentType | None:
    return _types.get(code)


def all_types() -> list[DocumentType]:
    return [_types[code] for code in sorted(_types)]


def codes() -> list[str]:
    return sorted(_types)
