"""Exception handler producing the error envelope of docs/API.md §2.

    {"error": {"code", "message", "message_en", "message_bn", "details": [...], "request_id"}}

`message` is in the request language (Accept-Language), `message_en` and `message_bn` are always present.
Unhandled exceptions become a generic 500 envelope (the traceback goes to the log, never to the client).
"""

from __future__ import annotations

import logging
from typing import Any

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, JsonResponse
from django.utils import translation
from rest_framework import exceptions as drf
from rest_framework.response import Response
from rest_framework.views import set_rollback

from core.common.context import get_request_id
from core.common.exceptions import ApiError

logger = logging.getLogger(__name__)

# code -> (status, English, Bangla). Used when the exception carries no specific message.
CATALOGUE: dict[str, tuple[int, str, str]] = {
    "validation_error": (400, "The request is invalid.", "অনুরোধটি সঠিক নয়।"),
    "not_authenticated": (401, "Authentication is required.", "লগইন করা আবশ্যক।"),
    "permission_denied": (403, "You do not have permission to do this.", "এই কাজের অনুমতি আপনার নেই।"),
    "not_found": (404, "Not found.", "পাওয়া যায়নি।"),
    "method_not_allowed": (405, "This method is not allowed.", "এই মেথডটি অনুমোদিত নয়।"),
    "not_acceptable": (406, "The requested format is not available.", "অনুরোধকৃত ফরম্যাট পাওয়া যায়নি।"),
    "unsupported_media_type": (415, "Unsupported media type.", "সমর্থিত নয় এমন মিডিয়া টাইপ।"),
    "rate_limited": (429, "Too many requests. Try again later.", "অনেক বেশি অনুরোধ। পরে আবার চেষ্টা করুন।"),
    "service_unavailable": (
        503,
        "A required service is temporarily unavailable.",
        "প্রয়োজনীয় একটি সেবা সাময়িকভাবে পাওয়া যাচ্ছে না।",
    ),
    "server_error": (500, "Something went wrong on our side.", "আমাদের দিকে একটি সমস্যা হয়েছে।"),
}

_DRF_CODES: list[tuple[type[Exception], str]] = [
    (drf.ValidationError, "validation_error"),
    (drf.ParseError, "validation_error"),
    (drf.NotAuthenticated, "not_authenticated"),
    (drf.AuthenticationFailed, "not_authenticated"),
    (drf.PermissionDenied, "permission_denied"),
    (drf.NotFound, "not_found"),
    (drf.MethodNotAllowed, "method_not_allowed"),
    (drf.NotAcceptable, "not_acceptable"),
    (drf.UnsupportedMediaType, "unsupported_media_type"),
    (drf.Throttled, "rate_limited"),
]


def _request_language(request: Any) -> str:
    header = ""
    if request is not None:
        meta = getattr(request, "META", None) or getattr(getattr(request, "_request", None), "META", {})
        header = meta.get("HTTP_ACCEPT_LANGUAGE", "")
    first = header.split(",")[0].strip().lower()
    return "bn" if first.startswith("bn") else "en"


def _join(prefix: str, key: str) -> str:
    if key.isdigit():
        return f"{prefix}[{key}]"
    return f"{prefix}.{key}" if prefix else key


def _flatten(detail: Any, prefix: str = "") -> list[dict[str, Any]]:
    """DRF validation detail -> [{"field", "code", "message"}]."""
    out: list[dict[str, Any]] = []
    if isinstance(detail, dict):
        for key, value in detail.items():
            path = _join(prefix, str(key))
            out.extend(_flatten(value, path))
    elif isinstance(detail, list):
        for index, value in enumerate(detail):
            if isinstance(value, (dict, list)):
                out.extend(_flatten(value, f"{prefix}[{index}]"))
            else:
                out.append(
                    {
                        "field": prefix or None,
                        "code": getattr(value, "code", "invalid"),
                        "message": str(value),
                    }
                )
    else:
        out.append({"field": prefix or None, "code": getattr(detail, "code", "invalid"), "message": str(detail)})
    return out


def envelope(
    *, code: str, status: int, message_en: str, message_bn: str, language: str, details: list[Any] | None = None
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message_bn if language == "bn" else message_en,
            "message_en": message_en,
            "message_bn": message_bn,
            "details": details or [],
            "request_id": get_request_id(),
        }
    }


def _build(exc: Exception, language: str) -> tuple[int, dict[str, Any], dict[str, str]]:
    headers: dict[str, str] = {}
    if isinstance(exc, ApiError):
        fallback_bn = CATALOGUE.get(exc.code, (0, "", ""))[2] or exc.default_message_bn
        return (
            exc.status_code,
            envelope(
                code=exc.code,
                status=exc.status_code,
                message_en=exc.message,
                message_bn=exc.message_bn or fallback_bn,
                language=language,
                details=exc.details,
            ),
            headers,
        )

    if isinstance(exc, Http404):
        code = "not_found"
    elif isinstance(exc, PermissionDenied):
        code = "permission_denied"
    else:
        code = next((c for cls, c in _DRF_CODES if isinstance(exc, cls)), "")

    if code:
        status, message_en, message_bn = CATALOGUE[code]
        details: list[Any] = []
        if isinstance(exc, drf.ValidationError):
            details = _flatten(exc.detail)
        wait = getattr(exc, "wait", None)
        if isinstance(exc, drf.Throttled) and wait is not None:
            headers["Retry-After"] = str(int(wait))
        auth_header = getattr(exc, "auth_header", None)
        if status == 401 and auth_header:
            headers["WWW-Authenticate"] = auth_header
        if isinstance(exc, drf.APIException) and not isinstance(exc, drf.ValidationError):
            text = str(exc.detail)
            # Keep DRF's own message only when it is specific (not the generic default of its class).
            if text and text != str(type(exc).default_detail):
                message_en = text
        return (
            status,
            envelope(
                code=code,
                status=status,
                message_en=message_en,
                message_bn=message_bn,
                language=language,
                details=details,
            ),
            headers,
        )

    status, message_en, message_bn = CATALOGUE["server_error"]
    return (
        status,
        envelope(code="server_error", status=status, message_en=message_en, message_bn=message_bn, language=language),
        headers,
    )


def exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    language = _request_language(context.get("request"))
    status, body, headers = _build(exc, language)
    if status >= 500:
        logger.error("unhandled exception", exc_info=exc)
    set_rollback()  # with ATOMIC_REQUESTS a handled error must not commit partial writes
    with translation.override(language):
        return Response(body, status=status, headers=headers)


def _json_error(request: HttpRequest, code: str) -> JsonResponse:
    language = _request_language(request)
    status, message_en, message_bn = CATALOGUE[code]
    return JsonResponse(
        envelope(code=code, status=status, message_en=message_en, message_bn=message_bn, language=language),
        status=status,
    )


def json_404(request: HttpRequest, exception: Exception | None = None) -> JsonResponse:
    return _json_error(request, "not_found")


def json_500(request: HttpRequest) -> JsonResponse:
    return _json_error(request, "server_error")
