"""Events of the audit app that can notify somebody (see core/notifications/registry.py)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from django.utils import timezone

from core.notifications.registry import DefaultRule, EventContext, EventTypeDef, Text, register

from . import useragent
from .models import ApiSession


def _session_context(payload: Mapping[str, Any]) -> EventContext | None:
    session = ApiSession.objects.filter(pk=uuid.UUID(str(payload["session_id"]))).select_related("user").first()
    if session is None:
        return None
    agent = useragent.parse(session.user_agent)
    return EventContext(
        data={
            "user_name": session.user.display_name or session.user.username,
            "browser": agent.browser,
            "os": agent.os,
            "device": agent.device,
            "time": timezone.localtime(session.started_at).strftime("%d/%m/%Y %H:%M"),
        },
        subject_user_id=session.user_id,
        link="/me/sessions",
    )


register(
    EventTypeDef(
        code="audit.login.new_device",
        name_en="Sign-in from a new device",
        name_bn="নতুন ডিভাইস থেকে সাইন-ইন",
        build=_session_context,
        subject_only=True,
        admin_bcc=True,
        variables=("user_name", "browser", "os", "device", "time", "organization_name", "recipient_name"),
        default_rule=DefaultRule(("EMAIL", "IN_APP"), {"event_user": True}),
        templates={
            "en": Text(
                "New sign-in to your account",
                "Hello {{ recipient_name }},\nyour account was used from a device we have not seen before "
                '({{ browser|default:"unknown browser" }}, {{ os|default:"unknown system" }}) on {{ time }}. '
                "If this was not you, tell your administrator.",
            ),
            "bn": Text(
                "আপনার অ্যাকাউন্টে নতুন সাইন-ইন",
                "{{ recipient_name }},\n{{ time }} তারিখে আপনার অ্যাকাউন্টটি এমন একটি ডিভাইস থেকে ব্যবহৃত হয়েছে যা আগে দেখা "
                'যায়নি ({{ browser|default:"অজানা ব্রাউজার" }}, {{ os|default:"অজানা সিস্টেম" }})। এটি আপনি না হলে আপনার '
                "অ্যাডমিনকে জানান।",
            ),
        },
    )
)
