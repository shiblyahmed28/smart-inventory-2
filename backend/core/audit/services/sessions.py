"""API sessions and force logout.

A Keycloak access token stays valid until it expires, whatever happens to the session behind it, so ending a session
has two halves: a deny list in the shared cache (effective on the next request) and the Keycloak call (no new tokens).
The deny list is written first: if Keycloak cannot be reached the caller gets 503 and every token issued so far is
dead. A Keycloak session this API has never seen can still refresh until the call is repeated and succeeds.

Two kinds of entry: one per `sid`, and one per user ("tokens issued up to this second are dead") for "sign out
everywhere", which also covers sessions this API has never seen.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable, Mapping
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed

from core.accounts.adapters.keycloak_admin import KeycloakAdminError
from core.accounts.models import User
from core.common import events
from core.common.exceptions import PermissionDeniedError, ServiceUnavailable
from core.organizations import selectors as organization_selectors
from core.organizations.models import Organization

from .. import useragent
from ..context import client_info
from ..models import ApiSession, EndReason
from .log import record

logger = logging.getLogger(__name__)

SEEN_SECONDS = 60  # `last_seen_at` is written at most once a minute per session


def _sid_key(sid: str) -> str:
    return f"audit:denied_sid:{sid}"


def _user_key(keycloak_sub: str) -> str:
    return f"audit:denied_before:{keycloak_sub}"


def _seen_key(sid: str) -> str:
    return f"audit:seen_sid:{sid}"


def session_id_of(claims: Mapping[str, Any]) -> str:
    return str(claims.get("sid") or claims.get("session_state") or "")[:128]


def deny_sessions(sids: Iterable[str]) -> None:
    for sid in sids:
        cache.set(_sid_key(sid), 1, settings.SESSION_DENY_SECONDS)


def deny_tokens_issued_until_now(user: User) -> None:
    cache.set(_user_key(user.keycloak_sub), int(time.time()), settings.SESSION_DENY_SECONDS)


def _ended() -> AuthenticationFailed:
    return AuthenticationFailed("This session has been ended. Sign in again.")


def admit(user: User, claims: Mapping[str, Any], request: Any) -> None:
    """Called by the authentication class for every valid token of an active user. Raises `AuthenticationFailed` for a
    token of an ended session; otherwise keeps the session's row up to date (throttled)."""
    sid = session_id_of(claims)
    user_key = _user_key(user.keycloak_sub)
    denied = cache.get_many([user_key, *([_sid_key(sid)] if sid else [])])
    if sid and _sid_key(sid) in denied:
        raise _ended()
    if user_key in denied:
        issued_at = claims.get("iat")
        if not isinstance(issued_at, (int, float)) or issued_at <= denied[user_key]:
            raise _ended()
    if not sid or not cache.add(_seen_key(sid), 1, SEEN_SECONDS):
        return

    now = timezone.now()
    client = client_info(request)
    session, created = ApiSession.objects.get_or_create(
        keycloak_session_id=sid,
        defaults={
            "user": user,
            "started_at": now,
            "last_seen_at": now,
            "ip": client.ip,
            "user_agent": client.user_agent,
        },
    )
    if created:
        _announce_new_device(session)
        return
    if session.ended_at is not None:  # the deny entry was lost (cache flush): the row is the durable record
        deny_sessions([sid])
        cache.delete(_seen_key(sid))
        raise _ended()
    ApiSession.objects.filter(pk=session.pk, ended_at__isnull=True).update(
        last_seen_at=now, ip=client.ip, user_agent=client.user_agent
    )


def _announce_new_device(session: ApiSession) -> None:
    """Publish `audit.login.new_device` when the person has signed in before, but never with this browser and system.
    It is addressed to the person's default organization, whose rules decide how they are told."""
    if not session.user_agent:
        return
    agent = useragent.parse(session.user_agent)
    earlier = list(
        ApiSession.objects.filter(user_id=session.user_id)
        .exclude(pk=session.pk)
        .exclude(user_agent="")
        .values_list("user_agent", flat=True)
        .distinct()[:200]
    )
    if not earlier or any(useragent.parse(value) == agent for value in earlier):
        return
    membership = organization_selectors.default_membership(session.user)
    if membership is None:
        return
    events.publish(
        "audit.login.new_device",
        organization_id=membership.organization_id,
        user_id=session.user_id,
        session_id=session.pk,
    )


def _keycloak_failed(exc: KeycloakAdminError) -> ServiceUnavailable:
    logger.warning("keycloak logout failed: %s", exc)
    return ServiceUnavailable(
        "Access to this API was ended, but the identity provider could not be told. Try again shortly.",
        message_bn="এই এপিআইতে প্রবেশ বন্ধ করা হয়েছে, কিন্তু পরিচয় সেবাকে জানানো যায়নি। একটু পরে আবার চেষ্টা করুন।",
    )


def _guard(actor: User, organization: Organization, target: User) -> None:
    """Signing somebody out is managing that person: the same rules as editing or deactivating them (phase 1 B2)."""
    from core.accounts import services as account_services

    if target.is_super_admin and not actor.is_super_admin:
        raise PermissionDeniedError()
    account_services.guard_identity_write(actor, organization, target)


def _end_one(actor: User, session: ApiSession, reason: str, action: str, organization: Organization | None) -> None:
    from core.accounts import services as account_services

    sid = session.keycloak_session_id
    deny_sessions([sid])
    with transaction.atomic():
        ended = ApiSession.objects.filter(pk=session.pk, ended_at__isnull=True).update(
            ended_at=timezone.now(), end_reason=reason
        )
        if ended:
            record(
                actor, action, session, {"user": session.user_id},
                organization=organization, org_unit_id=account_services.unit_of(session.user),
            )  # fmt: skip
    try:
        account_services.keycloak().logout_session(sid)
    except KeycloakAdminError as exc:
        raise _keycloak_failed(exc) from None


def force_logout_session(actor: User, organization: Organization, session: ApiSession) -> None:
    """End one session of somebody else (or of the actor). Safe to repeat, e.g. after a 503."""
    _guard(actor, organization, session.user)
    _end_one(actor, session, EndReason.FORCED, "audit.session.force_logout", organization)


def end_own_session(user: User, session: ApiSession) -> None:
    """A person ends one of their own sessions. The caller has already checked that `session` is theirs."""
    _end_one(user, session, EndReason.LOGOUT, "audit.session.ended", None)


def force_logout_user(actor: User, organization: Organization, target: User) -> None:
    """End every session of `target`, including ones that never called this API."""
    from core.accounts import services as account_services

    _guard(actor, organization, target)
    deny_tokens_issued_until_now(target)
    open_sessions = ApiSession.objects.filter(user=target, ended_at__isnull=True)
    deny_sessions(list(open_sessions.values_list("keycloak_session_id", flat=True)))
    with transaction.atomic():
        count = open_sessions.update(ended_at=timezone.now(), end_reason=EndReason.FORCED)
        record(
            actor, "audit.user.force_logout", target, {"sessions_ended": count},
            organization=organization, org_unit_id=account_services.unit_of(target),
        )  # fmt: skip
    adapter = account_services.keycloak()
    try:
        deny_sessions(session.id for session in adapter.list_sessions(target.keycloak_sub))
        adapter.logout_user(target.keycloak_sub)
    except KeycloakAdminError as exc:
        raise _keycloak_failed(exc) from None
