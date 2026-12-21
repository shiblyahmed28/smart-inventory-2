from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from .context import client_info, client_var


class AuditContextMiddleware:
    """Makes the caller's IP and user agent available to `core.audit.services.record` without passing the request
    through every service."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        token = client_var.set(client_info(request))
        try:
            return self.get_response(request)
        finally:
            client_var.reset(token)
