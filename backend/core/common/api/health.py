"""Liveness and readiness. Plain Django views: no authentication, no database access for `live`."""

import logging
import urllib.request

import redis
from django.conf import settings
from django.db import connection
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)


@require_GET
def live(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok"})


def _check_db() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return True
    except Exception:
        logger.warning("readiness: database unavailable", exc_info=True)
        return False


def _check_redis() -> bool:
    try:
        client = redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
        return bool(client.ping())
    except Exception:
        logger.warning("readiness: redis unavailable", exc_info=True)
        return False


def _check_keycloak() -> bool:
    try:
        # S310: the URL comes from settings (KEYCLOAK_URL), never from a request.
        with urllib.request.urlopen(settings.KEYCLOAK_JWKS_URL, timeout=2) as response:  # noqa: S310
            return bool(response.status == 200)
    except Exception:
        logger.warning("readiness: keycloak unavailable", exc_info=True)
        return False


@require_GET
def ready(request: HttpRequest) -> JsonResponse:
    checks = {"database": _check_db(), "redis": _check_redis(), "keycloak": _check_keycloak()}
    ok = all(checks.values())
    return JsonResponse(
        {"status": "ok" if ok else "unavailable", "checks": {k: "ok" if v else "fail" for k, v in checks.items()}},
        status=200 if ok else 503,
    )
