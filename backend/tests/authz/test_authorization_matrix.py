"""Authorization matrix over every URL, for a signed-in user with no permissions (cross-app suite).

`test_role_matrix.py` next to this file does the same for the seeded roles.

For each route under /api/v1/: it declares explicit permission classes (never the deny-all default), an
anonymous caller gets 401 on every method, and a signed-in user without permissions gets the documented result.
Add new endpoints to EXPECTED when they are built; a route missing from it fails this test on purpose.
"""

from __future__ import annotations

import uuid

import pytest
from django.urls import URLPattern, URLResolver, get_resolver

from core.common.api.permissions import DenyAll

pytestmark = pytest.mark.django_db

METHODS = ["get", "post", "put", "patch", "delete"]

# route -> status for an authenticated user holding NO permissions. 200 = needs authentication only.
# 403 = the endpoint needs an organization context (header or default membership) and this user has none.
EXPECTED: dict[str, int] = {
    "api/v1/requisitions/": 403,
    "api/v1/requisitions/<uuid:pk>/": 403,
    "api/v1/requisitions/<uuid:pk>/submit/": 403,
    "api/v1/requisitions/<uuid:pk>/cancel/": 403,
    "api/v1/requisitions/<uuid:pk>/issue/": 403,
    "api/v1/requisitions/<uuid:pk>/reserve/": 403,
    "api/v1/requisitions/<uuid:pk>/handover-code/": 403,
    "api/v1/requisitions/<uuid:pk>/handover/": 403,
    "api/v1/requisitions/<uuid:pk>/slot/": 403,
    "api/v1/requisitions/<uuid:pk>/note/": 403,
    "api/v1/collection-slots/": 403,
    "api/v1/collection-slots/<uuid:pk>/": 403,
    "api/v1/requisitions/stores/": 403,
    "api/v1/requisitions/<uuid:pk>/quantities/": 403,
    "api/v1/custody/": 403,
    "api/v1/custody/mine/": 403,
    "api/v1/custody/clearance/": 403,
    "api/v1/custody/<uuid:pk>/": 403,
    "api/v1/custody/<uuid:pk>/transfer/": 403,
    "api/v1/custody/<uuid:pk>/write-off/": 403,
    "api/v1/entitlements/": 403,
    "api/v1/entitlements/<uuid:pk>/": 403,
    "api/v1/entitlements/<uuid:pk>/reactivate/": 403,
    "api/v1/approval-workflows/": 403,
    "api/v1/approval-workflows/<uuid:pk>/": 403,
    "api/v1/approval-workflows/<uuid:pk>/reactivate/": 403,
    "api/v1/approvals/": 403,
    "api/v1/approvals/inbox/": 403,
    "api/v1/approvals/document/": 403,
    "api/v1/approval-workflows/preview/": 403,  # POST only, but refused before the method
    "api/v1/approval-workflows/resolvers/": 403,
    "api/v1/approvals/<uuid:pk>/": 403,
    "api/v1/approvals/<uuid:pk>/act/": 403,
    "api/v1/approvals/<uuid:pk>/delegates/": 403,
    "api/v1/me/": 200,
    "api/v1/me/preferences/": 200,  # the caller's own preferences
    "api/v1/users/": 403,
    "api/v1/users/<uuid:pk>/": 403,
    "api/v1/users/<uuid:pk>/deactivate/": 403,
    "api/v1/users/<uuid:pk>/reactivate/": 403,
    "api/v1/users/<uuid:pk>/reset-password/": 403,
    "api/v1/employees/": 403,
    "api/v1/employees/<uuid:pk>/": 403,
    "api/v1/employees/<uuid:pk>/reactivate/": 403,
    "api/v1/organizations/": 200,  # lists only the caller's own organizations (none)
    "api/v1/organizations/<uuid:pk>/": 404,  # an organization the caller cannot see is not revealed
    "api/v1/organizations/<uuid:pk>/reactivate/": 405,  # GET on a POST-only action; super admin check applies to POST
    "api/v1/org-units/tree/": 403,
    "api/v1/org-units/": 403,
    "api/v1/org-units/<uuid:pk>/": 403,
    "api/v1/org-units/<uuid:pk>/move/": 403,
    "api/v1/org-units/<uuid:pk>/reactivate/": 403,
    "api/v1/cost-centres/": 403,
    "api/v1/cost-centres/<uuid:pk>/": 403,
    "api/v1/cost-centres/<uuid:pk>/reactivate/": 403,
    "api/v1/fiscal-years/": 403,
    "api/v1/fiscal-years/<uuid:pk>/": 403,
    "api/v1/memberships/": 403,
    "api/v1/memberships/<uuid:pk>/": 403,
    "api/v1/memberships/<uuid:pk>/reactivate/": 403,
    "api/v1/permissions/": 403,
    "api/v1/roles/": 403,
    "api/v1/roles/<uuid:pk>/": 403,
    "api/v1/roles/<uuid:pk>/reactivate/": 403,
    "api/v1/roles/<uuid:pk>/permissions/": 403,
    "api/v1/role-assignments/": 403,
    "api/v1/role-assignments/<uuid:pk>/": 403,
    "api/v1/users/<uuid:pk>/effective-access/": 403,
    "api/v1/users/<uuid:pk>/force-logout/": 403,
    "api/v1/audit-logs/": 403,
    "api/v1/audit-logs/<uuid:pk>/": 403,
    "api/v1/login-events/": 403,
    "api/v1/sessions/": 403,
    "api/v1/sessions/<uuid:pk>/force-logout/": 403,
    "api/v1/me/sessions/": 200,  # the caller's own sessions
    "api/v1/me/sessions/<uuid:pk>/end/": 405,  # GET on a POST-only action
    "api/v1/me/login-events/": 200,  # the caller's own history
    "api/v1/attachments/": 403,
    "api/v1/organization-logo/": 403,
    "api/v1/display-settings/": 403,
    "api/v1/attachments/<uuid:pk>/": 403,
    "api/v1/attachments/<uuid:pk>/download-url/": 403,
    "api/v1/opening-stock/": 403,
    "api/v1/stock-in/": 403,
    "api/v1/stock-in/<uuid:pk>/": 403,
    "api/v1/stock-in/<uuid:pk>/post/": 403,
    "api/v1/stock-out/": 403,
    "api/v1/stock-out/<uuid:pk>/": 403,
    "api/v1/stock-out/<uuid:pk>/post/": 403,
    "api/v1/returns/": 403,
    "api/v1/returns/<uuid:pk>/": 403,
    "api/v1/returns/<uuid:pk>/post/": 403,
    "api/v1/adjustments/": 403,
    "api/v1/adjustments/<uuid:pk>/": 403,
    "api/v1/adjustments/<uuid:pk>/post/": 403,
    "api/v1/status-changes/": 403,
    "api/v1/status-changes/<uuid:pk>/": 403,
    "api/v1/status-changes/<uuid:pk>/post/": 403,
    "api/v1/returns/<uuid:pk>/inspect/": 403,
    "api/v1/inventory-statuses/": 403,
    "api/v1/adjustment-reasons/": 403,
    "api/v1/items/<uuid:pk>/pools/": 403,
    "api/v1/pool-moves/": 403,
    "api/v1/pool-moves/<uuid:pk>/": 403,
    "api/v1/pool-moves/<uuid:pk>/post/": 403,
    "api/v1/stock-pools/": 403,
    "api/v1/stock-pools/<uuid:pk>/": 403,
    "api/v1/stock-pools/<uuid:pk>/reactivate/": 403,
    "api/v1/stock-grades/": 403,
    "api/v1/stock-grades/<uuid:pk>/": 403,
    "api/v1/stock-grades/<uuid:pk>/reactivate/": 403,
    "api/v1/location-usage/": 403,
    "api/v1/stock-transfers/": 403,
    "api/v1/stock-transfers/in-transit/": 403,
    "api/v1/stock-transfers/destinations/": 403,
    "api/v1/stock-transfers/<uuid:pk>/": 403,
    "api/v1/stock-transfers/<uuid:pk>/approve/": 403,
    "api/v1/stock-transfers/<uuid:pk>/dispatch/": 403,
    "api/v1/stock-transfers/<uuid:pk>/receive/": 403,
    "api/v1/stock-transfers/<uuid:pk>/resolve-discrepancy/": 403,
    "api/v1/stock-transfers/<uuid:pk>/cancel/": 403,
    "api/v1/reorder-events/": 403,
    "api/v1/reorder-events/<uuid:pk>/acknowledge/": 403,
    "api/v1/reservations/": 403,
    "api/v1/reservations/<uuid:pk>/release/": 403,
    "api/v1/item-valuations/": 403,
    "api/v1/item-valuations/<uuid:pk>/": 403,
    "api/v1/stock/": 403,
    "api/v1/stock/available/": 403,
    "api/v1/movements/": 403,
    "api/v1/items/<uuid:pk>/bin-card/": 403,
    "api/v1/transactions/": 403,
    "api/v1/transactions/<uuid:pk>/": 403,
    "api/v1/transactions/<uuid:pk>/reverse/": 403,
    "api/v1/lots/": 403,
    "api/v1/lots/<uuid:pk>/": 403,
    "api/v1/units/": 403,
    "api/v1/units/<uuid:pk>/": 403,
    "api/v1/units/<uuid:pk>/children/": 403,
    "api/v1/units/<uuid:pk>/history/": 403,
    "api/v1/units/<uuid:pk>/attach/": 403,
    "api/v1/units/<uuid:pk>/detach/": 403,
    "api/v1/label-templates/": 403,
    "api/v1/label-templates/<uuid:pk>/": 403,
    "api/v1/labels/print/": 403,
    "api/v1/scan/resolve/": 403,
    "api/v1/mass-stock-in/": 403,
    "api/v1/mass-stock-in/<uuid:pk>/": 403,
    "api/v1/mass-stock-in/<uuid:pk>/scans/": 403,
    "api/v1/mass-stock-in/<uuid:pk>/lines/<uuid:line_id>/": 403,
    "api/v1/mass-stock-in/<uuid:pk>/post/": 403,
    "api/v1/mass-stock-out/": 403,
    "api/v1/mass-stock-out/<uuid:pk>/": 403,
    "api/v1/mass-stock-out/<uuid:pk>/scans/": 403,
    "api/v1/mass-stock-out/<uuid:pk>/lines/<uuid:line_id>/": 403,
    "api/v1/mass-stock-out/<uuid:pk>/post/": 403,
    "api/v1/identification-policies/": 403,
    "api/v1/identification-policies/<uuid:pk>/": 403,
    "api/v1/labels/preview/": 403,
    "api/v1/dashboards/": 403,
    "api/v1/dashboards/<str:code>/layout/": 403,
    "api/v1/dashboards/<str:code>/role-layout/": 403,
    "api/v1/dashboard-widgets/<str:code>/data/": 403,
    "api/v1/reports/": 403,
    "api/v1/reports/<str:code>/data/": 403,
    "api/v1/reports/<str:code>/export/": 403,
    "api/v1/reports/<str:code>/access/": 403,
    "api/v1/report-executions/": 403,
    "api/v1/snapshots/": 403,
    "api/v1/snapshots/<uuid:pk>/lines/": 403,
    "api/v1/snapshots/<uuid:pk>/statement/": 403,
    "api/v1/search/": 403,
    "api/v1/report-executions/<uuid:pk>/": 403,
    "api/v1/report-executions/<uuid:pk>/download-url/": 403,
    "api/v1/saved-reports/": 403,
    "api/v1/saved-reports/<uuid:pk>/": 403,
    "api/v1/labels/jobs/": 403,
    "api/v1/identifiers/": 403,
    "api/v1/identifiers/<uuid:pk>/": 403,
    "api/v1/identifiers/<uuid:pk>/deactivate/": 403,
    "api/v1/settings/": 403,
    "api/v1/settings/<str:key>/": 403,
    "api/v1/feature-flags/": 403,
    "api/v1/feature-flags/<str:key>/": 403,
    "api/v1/terminology/": 403,
    "api/v1/terminology/<uuid:pk>/": 403,
    "api/v1/number-series/": 403,
    "api/v1/number-series/<uuid:pk>/": 403,
    "api/v1/notifications/": 403,
    "api/v1/notifications/unread-count/": 403,
    "api/v1/notifications/read-all/": 403,
    "api/v1/notifications/<uuid:pk>/read/": 403,
    "api/v1/event-types/": 403,
    "api/v1/notification-rules/": 403,
    "api/v1/notification-rules/<uuid:pk>/": 403,
    "api/v1/notification-rules/<uuid:pk>/reactivate/": 403,
    "api/v1/notification-templates/": 403,
    "api/v1/notification-templates/<uuid:pk>/": 403,
    "api/v1/notification-templates/preview/": 403,
    "api/v1/notification-deliveries/": 403,
    "api/v1/notification-deliveries/<uuid:pk>/": 403,
    "api/v1/email-config/": 403,
    "api/v1/email-config/test/": 403,
    "api/v1/uoms/": 403,
    "api/v1/uoms/<uuid:pk>/": 403,
    "api/v1/uoms/<uuid:pk>/reactivate/": 403,
    "api/v1/uom-conversions/": 403,
    "api/v1/uom-conversions/<uuid:pk>/": 403,
    "api/v1/uom-conversions/<uuid:pk>/reactivate/": 403,
    "api/v1/categories/": 403,
    "api/v1/categories/<uuid:pk>/": 403,
    "api/v1/categories/<uuid:pk>/reactivate/": 403,
    "api/v1/item-types/": 403,
    "api/v1/item-types/<uuid:pk>/": 403,
    "api/v1/item-types/<uuid:pk>/reactivate/": 403,
    "api/v1/brands/": 403,
    "api/v1/brands/<uuid:pk>/": 403,
    "api/v1/brands/<uuid:pk>/reactivate/": 403,
    "api/v1/manufacturers/": 403,
    "api/v1/manufacturers/<uuid:pk>/": 403,
    "api/v1/manufacturers/<uuid:pk>/reactivate/": 403,
    "api/v1/items/": 403,
    "api/v1/items/<uuid:pk>/": 403,
    "api/v1/items/<uuid:pk>/reactivate/": 403,
    "api/v1/custom-fields/": 403,
    "api/v1/custom-fields/<uuid:pk>/": 403,
    "api/v1/custom-fields/<uuid:pk>/reactivate/": 403,
    "api/v1/suppliers/": 403,
    "api/v1/suppliers/<uuid:pk>/": 403,
    "api/v1/suppliers/<uuid:pk>/reactivate/": 403,
    "api/v1/parties/": 403,
    "api/v1/parties/<uuid:pk>/": 403,
    "api/v1/parties/<uuid:pk>/reactivate/": 403,
    "api/v1/categories/tree/": 403,
    "api/v1/categories/<uuid:pk>/move/": 403,
    "api/v1/import-entities/": 403,
    "api/v1/import-templates/<str:entity>/": 403,
    "api/v1/import-exports/<str:entity>/": 403,
    "api/v1/import-jobs/": 403,
    "api/v1/import-jobs/<uuid:pk>/": 403,
    "api/v1/import-jobs/<uuid:pk>/rows/": 403,
    "api/v1/import-jobs/<uuid:pk>/commit/": 403,
    "api/v1/import-jobs/<uuid:pk>/discard/": 403,
    "api/v1/import-jobs/<uuid:pk>/error-file/": 403,
    "api/v1/warehouses/": 403,
    "api/v1/warehouses/<uuid:pk>/": 403,
    "api/v1/warehouses/<uuid:pk>/reactivate/": 403,
    "api/v1/warehouses/<uuid:pk>/locations/": 403,
    "api/v1/warehouses/<uuid:pk>/team/": 403,
    "api/v1/item-warehouse-policies/": 403,
    "api/v1/item-warehouse-policies/<uuid:pk>/": 403,
    "api/v1/item-type-warehouse-rules/": 403,
    "api/v1/item-type-warehouse-rules/<uuid:pk>/": 403,
    "api/v1/locations/": 403,
    "api/v1/locations/bulk/": 403,
    "api/v1/locations/<uuid:pk>/": 403,
    "api/v1/locations/<uuid:pk>/reactivate/": 403,
    "api/v1/locations/<uuid:pk>/move/": 403,
    "api/v1/location-levels/": 403,
}


def _routes(patterns, prefix=""):
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            yield from _routes(pattern.url_patterns, route)
        elif isinstance(pattern, URLPattern):
            yield route, pattern.callback


def api_routes():
    return sorted((r, cb) for r, cb in _routes(get_resolver().url_patterns) if r.startswith("api/v1/"))


def concrete(route: str) -> str:
    import re

    return "/" + re.sub(r"<[^>]+>", str(uuid.uuid4()), route)


def test_every_api_route_is_in_the_matrix():
    assert {r for r, _ in api_routes()} == set(EXPECTED), "add the new route to EXPECTED with its permission outcome"


@pytest.mark.parametrize(("route", "callback"), api_routes(), ids=lambda v: v if isinstance(v, str) else "")
def test_route_declares_its_own_permission(route, callback):
    view_class = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    assert view_class is not None, f"{route} is not a DRF view"
    classes = list(view_class.permission_classes)
    assert classes and DenyAll not in classes, f"{route} must declare explicit permission classes"


@pytest.mark.parametrize(("route", "callback"), api_routes(), ids=lambda v: v if isinstance(v, str) else "")
def test_anonymous_is_401_on_every_method(route, callback, api_client):
    for method in METHODS:
        res = getattr(api_client, method)(concrete(route))
        assert res.status_code in (401,), f"{method.upper()} /{route} -> {res.status_code}"
        assert res.json()["error"]["code"] == "not_authenticated"


@pytest.mark.parametrize(("route", "callback"), api_routes(), ids=lambda v: v if isinstance(v, str) else "")
def test_authenticated_without_permissions(route, callback, auth_client):
    res = auth_client().get(concrete(route))
    assert res.status_code == EXPECTED[route], f"/{route} -> {res.status_code}"


def test_public_routes_are_exactly_health_docs_and_the_signed_download(api_client):
    # The download route takes no bearer token: a short-lived signature is its credential (core/files/tests).
    public = {"api/health/live", "api/health/ready", "api/schema/", "api/docs/", "api/files/download/<str:token>/"}
    public.add("api/reports/download/<str:token>/")
    assert api_client.get("/api/reports/download/unsigned/").status_code == 404
    assert api_client.get("/api/files/download/unsigned/").status_code == 404
    assert api_client.get("/api/health/live").status_code == 200
    assert {r for r, _ in _routes(get_resolver().url_patterns) if not r.startswith("api/v1/")} == public
