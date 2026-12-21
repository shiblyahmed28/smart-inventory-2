from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from . import selectors


class RbacRequestCacheMiddleware:
    """Gives every request its own scope memo, so `effective_scope` is computed once per (user, organization)."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        token = selectors._request_memo.set({})
        try:
            return self.get_response(request)
        finally:
            selectors._request_memo.reset(token)
