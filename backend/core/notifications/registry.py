"""Event types that can notify somebody. Declared in code, like permissions and settings: the app that publishes a
domain event describes it in its `events.py`::

    register(EventTypeDef("rbac.assignment.created", "Role granted", "ভূমিকা প্রদান", build=_context, templates={...}))

`build(payload)` turns the ids of the domain event into an `EventContext`; it runs in the worker and may return None
(the object is gone: nothing to tell anybody).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class EventContext:
    data: dict[str, Any]  # what templates can show: plain strings and numbers only
    subject_user_id: uuid.UUID | None = None  # the person the event is about (recipient `event_user`)
    org_unit_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None
    link: str = ""  # path in the web app


@dataclass(frozen=True)
class Text:
    subject: str
    body: str


@dataclass(frozen=True)
class DefaultRule:
    channels: tuple[str, ...]
    recipients: Mapping[str, Any]
    enabled: bool = True  # False: the rule is created switched off (a busy event an organization turns on if it wants)


@dataclass(frozen=True)
class Attached:
    """A file that goes with an e-mail: already in the file storage under `key`."""

    name: str
    content_type: str
    key: str


# (payload, recipient, language, send) -> the files of exactly this person, or None: this event is nothing for them.
# With `send` false no mail will leave: only say whether it is theirs (an empty list), build nothing.
AttachmentBuilder = Callable[[Mapping[str, Any], Any, str, bool], "list[Attached] | None"]


@dataclass(frozen=True)
class EventTypeDef:
    code: str
    name_en: str
    name_bn: str
    build: Callable[[Mapping[str, Any]], EventContext | None]
    templates: Mapping[str, Text]  # language -> wording used until an organization writes its own
    default_rule: DefaultRule
    subject_only: bool = False  # private to the person it is about: rules may only name `event_user`
    permission: str | None = None  # what a named user must hold for the event's unit or warehouse to receive it
    admin_bcc: bool = False  # a system notification: its e-mails carry the administrator copy (D-014)
    variables: tuple[str, ...] = field(default=())  # names available to templates, for the editor
    # an event with files of its own for each person: nobody outside the organization receives it
    attachments: AttachmentBuilder | None = None

    @property
    def module(self) -> str:
        return self.code.split(".", 1)[0]


_types: dict[str, EventTypeDef] = {}


def register(*definitions: EventTypeDef) -> None:
    for definition in definitions:
        existing = _types.get(definition.code)
        if existing is not None and existing != definition:
            raise ValueError(f"Event type {definition.code!r} is already registered differently")
        if "en" not in definition.templates or "bn" not in definition.templates:
            raise ValueError(f"Event type {definition.code!r} needs default wording in en and bn")
        _types[definition.code] = definition


def get(code: str) -> EventTypeDef | None:
    return _types.get(code)


def all_types() -> list[EventTypeDef]:
    return sorted(_types.values(), key=lambda t: t.code)


def unregister(code: str) -> None:
    """Test helper."""
    _types.pop(code, None)
