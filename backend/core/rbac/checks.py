"""Django system check: every API view declares its permission (docs/modules/rbac.md rule 7, invariant 13).

Fails `manage.py check` / startup (`rbac.E001`) for a view under `api/` that keeps the deny-all default or declares no
permission classes, and (`rbac.E002`) for a view that uses `RequiresPermission` without `required_permission`.
Health, schema and docs are public on purpose (allow-list below).
"""

from __future__ import annotations

from typing import Any

from django.core import checks
from django.urls import URLPattern, URLResolver, get_resolver

from core.common.api.permissions import DenyAll

from .api.permissions import RequiresPermission

PUBLIC_ROUTES = ("api/health/live", "api/health/ready", "api/schema/", "api/docs/")


def _routes(patterns: Any, prefix: str = "") -> Any:
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            yield from _routes(pattern.url_patterns, route)
        elif isinstance(pattern, URLPattern):
            yield route, pattern.callback


@checks.register("rbac")
def check_api_permissions(app_configs: Any = None, **kwargs: Any) -> list[checks.CheckMessage]:
    problems: list[checks.CheckMessage] = []
    for route, callback in _routes(get_resolver().url_patterns):
        if not route.startswith("api/") or route.startswith(PUBLIC_ROUTES):
            continue
        view_class = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
        if view_class is None:
            problems.append(checks.Error(f"/{route} is not a DRF view and has no permission.", id="rbac.E001"))
            continue
        classes = list(getattr(view_class, "permission_classes", []))
        if not classes or DenyAll in classes:
            problems.append(
                checks.Error(
                    f"/{route} ({view_class.__name__}) does not declare permission_classes.",
                    hint="Set permission_classes (RequiresPermission + required_permission, or IsAuthenticatedUser).",
                    id="rbac.E001",
                )
            )
        elif any(isinstance(c, type) and issubclass(c, RequiresPermission) for c in classes) and not getattr(
            view_class, "required_permission", None
        ):
            problems.append(
                checks.Error(
                    f"/{route} ({view_class.__name__}) uses RequiresPermission without required_permission.",
                    id="rbac.E002",
                )
            )
    return problems
