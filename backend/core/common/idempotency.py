"""`Idempotency-Key` support for mutating endpoints (D-006, AGENTS.md invariant 9).

Usage on a DRF view method::

    class ApproveView(APIView):
        @idempotent
        def post(self, request, pk): ...

Rules: the header is required (UUID); the first successful response is stored for 7 days and replayed for the same
key and body; the same key with a different body (or another path) is 409 `idempotency_conflict`; a key whose
request is still running is 409 `conflict`; failed requests release the key so the client can retry.
"""

from __future__ import annotations

import functools
import hashlib
import json
import uuid
from collections.abc import Callable
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.utils.encoders import JSONEncoder

from .exceptions import ConflictError, IdempotencyConflict, ValidationFailed
from .models import IdempotencyKey

HEADER = "Idempotency-Key"
REPLAY_HEADER = "Idempotent-Replayed"


def _owner(request: Any) -> str:
    user = getattr(request, "user", None)
    pk = getattr(user, "pk", None)
    return str(pk) if pk else "anonymous"


def _request_hash(request: Any) -> str:
    digest = hashlib.sha256()
    digest.update(request.method.encode())
    digest.update(b"\0")
    digest.update(request.path.encode())
    digest.update(b"\0")
    # Hash the parsed body (canonical JSON), not the raw stream: a permission class or serializer that already read
    # `request.data` would make `request.body` raise. The active organization is part of the request (1.1).
    digest.update(request.headers.get("X-Organization-Id", "").lower().encode())
    digest.update(b"\0")
    digest.update(json.dumps(request.data, sort_keys=True, default=str, separators=(",", ":")).encode())
    return digest.hexdigest()


def purge_expired() -> int:
    """Delete expired keys (called by a Celery beat task from 0.5)."""
    deleted, _ = IdempotencyKey.objects.filter(expires_at__lt=timezone.now()).delete()
    return deleted


def _claim(owner: str, key: str, request: Any, request_hash: str) -> IdempotencyKey | None:
    """Insert the claim row (autocommit, visible to concurrent requests). None means someone holds it."""
    now = timezone.now()
    IdempotencyKey.objects.filter(owner=owner, key=key, expires_at__lt=now).delete()  # expired -> reusable
    try:
        with transaction.atomic():
            return IdempotencyKey.objects.create(
                owner=owner,
                key=key,
                method=request.method,
                path=request.path[:500],
                request_hash=request_hash,
                expires_at=now + settings.IDEMPOTENCY_TTL,
            )
    except IntegrityError:
        return None


def _take_over_stale(existing: IdempotencyKey) -> bool:
    """A claim with no response older than `IDEMPOTENCY_STALE_AFTER` belongs to a worker that was killed.

    Exactly one concurrent request wins the take-over (compare-and-set on `created_at`)."""
    now = timezone.now()
    if existing.created_at > now - settings.IDEMPOTENCY_STALE_AFTER:
        return False
    won = IdempotencyKey.objects.filter(
        pk=existing.pk, response_status__isnull=True, created_at=existing.created_at
    ).update(created_at=now)
    return bool(won)


def idempotent[F: Callable[..., Any]](view_method: F) -> F:
    @functools.wraps(view_method)
    def wrapper(self: Any, request: Any, *args: Any, **kwargs: Any) -> Any:
        raw_key = request.headers.get(HEADER, "").strip()
        try:
            key = str(uuid.UUID(raw_key))
        except ValueError:
            raise ValidationFailed(
                f"The {HEADER} header is required and must be a UUID.",
                message_bn=f"{HEADER} হেডার আবশ্যক এবং অবশ্যই UUID হতে হবে।",
                code="idempotency_key_required",
                details=[{"field": HEADER, "code": "required", "message": "A UUID is required."}],
            ) from None

        owner = _owner(request)
        request_hash = _request_hash(request)
        claim = _claim(owner, key, request, request_hash)

        if claim is None:
            existing = IdempotencyKey.objects.filter(owner=owner, key=key).first()
            if existing is None:  # released between our insert attempt and the read: ask the client to retry
                raise ConflictError("Please retry the request.", message_bn="অনুরোধটি আবার পাঠান।")
            if existing.request_hash != request_hash:
                raise IdempotencyConflict()
            if existing.response_status is None and _take_over_stale(existing):
                claim = existing  # the first attempt died without releasing the key: this request runs instead
            elif existing.response_status is None:
                raise ConflictError(
                    "The first request with this key is still being processed.",
                    message_bn="এই কী দিয়ে প্রথম অনুরোধটি এখনও প্রক্রিয়াধীন।",
                )
            else:
                replay = Response(existing.response_body, status=existing.response_status)
                replay[REPLAY_HEADER] = "true"
                return replay

        try:
            response = view_method(self, request, *args, **kwargs)
        except BaseException:
            claim.delete()  # failure releases the key so the client can retry after fixing the cause
            raise

        if isinstance(response, Response) and 200 <= response.status_code < 300:
            claim.response_status = response.status_code
            claim.response_body = json.loads(json.dumps(response.data, cls=JSONEncoder))
            claim.save(update_fields=["response_status", "response_body"])
        else:
            claim.delete()
        return response

    return wrapper  # type: ignore[return-value]
