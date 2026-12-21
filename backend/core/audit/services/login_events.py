"""Copying Keycloak's user events into the login history (beat: every 5 minutes)."""

from __future__ import annotations

import ipaddress
from datetime import timedelta
from typing import cast

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from core.accounts import selectors as account_selectors
from core.common.adapters import registry

from .. import geo, useragent
from ..adapters.keycloak_events import KeycloakEvent, KeycloakEventsAdapter
from ..models import ApiSession, EndReason, LoginEvent

FIRST_RUN_LOOKBACK = timedelta(days=7)
# Each run re-reads a little of the past: Keycloak may store an event after a later one. The unique event id dedups.
OVERLAP = timedelta(minutes=15)


def _ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def sync() -> int:
    """Copy the events that are not here yet. Returns how many were added; running it twice adds nothing."""
    latest = LoginEvent.objects.aggregate(at=Max("at"))["at"]
    since = latest - OVERLAP if latest else timezone.now() - FIRST_RUN_LOOKBACK
    adapter = cast(KeycloakEventsAdapter, registry.get("keycloak_events"))
    fetched = {event.id: event for event in adapter.fetch(since)}
    known = set(LoginEvent.objects.filter(keycloak_event_id__in=fetched).values_list("keycloak_event_id", flat=True))
    new = [event for event_id, event in fetched.items() if event_id not in known]

    with transaction.atomic():
        if new:
            _insert(new)
        _fill_user_agents()
    return len(new)


def _insert(events: list[KeycloakEvent]) -> None:
    users = account_selectors.user_ids_by_sub({event.user_id for event in events if event.user_id})
    rows = []
    with geo.lookups() as locate:
        for event in events:
            agent = useragent.parse(event.user_agent)
            ip = _ip(event.ip_address)
            country, city = locate(ip)
            rows.append(
                LoginEvent(
                    user_id=users.get(event.user_id),
                    username_attempted=event.username,
                    event_type=event.type,
                    keycloak_event_id=event.id,
                    keycloak_session_id=event.session_id,
                    ip=ip,
                    user_agent=event.user_agent,
                    browser=agent.browser,
                    os=agent.os,
                    device=agent.device,
                    geo_country=country,
                    geo_city=city,
                    at=event.at,
                )
            )
    LoginEvent.objects.bulk_create(rows, ignore_conflicts=True)  # a concurrent run may have inserted some already

    signed_out = {event.session_id for event in events if event.type == "LOGOUT" and event.session_id}
    if signed_out:
        ApiSession.objects.filter(keycloak_session_id__in=signed_out, ended_at__isnull=True).update(
            ended_at=timezone.now(), end_reason=EndReason.LOGOUT
        )


def _fill_user_agents() -> None:
    """Keycloak's stored events carry no User-Agent. Once the same session has called the API we know it."""
    recent = LoginEvent.objects.filter(user_agent="", at__gte=timezone.now() - timedelta(days=1)).exclude(
        keycloak_session_id=""
    )
    sids = set(recent.values_list("keycloak_session_id", flat=True))
    if not sids:
        return
    agents = (
        ApiSession.objects.filter(keycloak_session_id__in=sids)
        .exclude(user_agent="")
        .values_list("keycloak_session_id", "user_agent")
    )
    for sid, value in agents:
        agent = useragent.parse(value)
        recent.filter(keycloak_session_id=sid).update(
            user_agent=value, browser=agent.browser, os=agent.os, device=agent.device
        )
