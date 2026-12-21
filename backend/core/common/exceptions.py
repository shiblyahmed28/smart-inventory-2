"""Domain exceptions that map to the error envelope (docs/API.md §2)."""

from __future__ import annotations


class ApiError(Exception):
    """Base for errors with a stable machine code, an HTTP status and bilingual messages."""

    status_code = 500
    code = "server_error"
    default_message = "Something went wrong."
    default_message_bn = "কিছু ভুল হয়েছে।"

    def __init__(
        self,
        message: str | None = None,
        *,
        message_bn: str | None = None,
        code: str | None = None,
        details: list[dict[str, object]] | None = None,
    ) -> None:
        self.message = message or self.default_message
        self.message_bn = message_bn or (self.default_message_bn if message is None else None)
        if code:
            self.code = code
        self.details = details or []
        super().__init__(self.message)


class PermissionDeniedError(ApiError):
    status_code = 403
    code = "permission_denied"
    default_message = "You do not have permission to do this."
    default_message_bn = "এই কাজটি করার অনুমতি আপনার নেই।"


class ConflictError(ApiError):
    status_code = 409
    code = "conflict"
    default_message = "The request conflicts with the current state."
    default_message_bn = "অনুরোধটি বর্তমান অবস্থার সঙ্গে সাংঘর্ষিক।"


class InvalidState(ConflictError):
    code = "invalid_state"
    default_message = "This action is not allowed in the current status."
    default_message_bn = "বর্তমান অবস্থায় এই কাজটি করা যাবে না।"


class IdempotencyConflict(ConflictError):
    code = "idempotency_conflict"
    default_message = "This Idempotency-Key was already used with a different request."
    default_message_bn = "এই Idempotency-Key আগে অন্য অনুরোধে ব্যবহার করা হয়েছে।"


class PreconditionFailed(ApiError):
    status_code = 412
    code = "precondition_failed"
    default_message = "The record was changed by someone else. Reload and try again."
    default_message_bn = "রেকর্ডটি অন্য কেউ পরিবর্তন করেছেন। আবার লোড করে চেষ্টা করুন।"


class UnprocessableError(ApiError):
    """A business rule refused the request (insufficient_stock, item_locked, ...). Pass a specific `code`."""

    status_code = 422
    code = "unprocessable"
    default_message = "The request cannot be processed."
    default_message_bn = "অনুরোধটি প্রক্রিয়া করা যাচ্ছে না।"


class NotFoundError(ApiError):
    """Also used for out-of-scope objects so scope is not leaked (AGENTS.md invariant 12)."""

    status_code = 404
    code = "not_found"
    default_message = "Not found."
    default_message_bn = "পাওয়া যায়নি।"


class ValidationFailed(ApiError):
    status_code = 400
    code = "validation_error"
    default_message = "The request is invalid."
    default_message_bn = "অনুরোধটি সঠিক নয়।"


class ServiceUnavailable(ApiError):
    """A dependency (database, Keycloak, Redis) cannot be reached."""

    status_code = 503
    code = "service_unavailable"
    default_message = "A required service is temporarily unavailable. Try again shortly."
    default_message_bn = "প্রয়োজনীয় একটি সেবা সাময়িকভাবে পাওয়া যাচ্ছে না। একটু পরে আবার চেষ্টা করুন।"
