from django.conf import settings
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny

from apps.analytics.api.report_views import ReportDownloadView
from core.common.api import health
from core.common.api.exceptions import json_404, json_500
from core.files.api.views import AttachmentDownloadView

urlpatterns = [
    path("api/health/live", health.live, name="health-live"),
    path("api/health/ready", health.ready, name="health-ready"),
    path("api/v1/", include("core.accounts.api.urls")),
    path("api/v1/", include("core.organizations.api.urls")),
    path("api/v1/", include("core.rbac.api.urls")),
    path("api/v1/", include("core.audit.api.urls")),
    path("api/v1/", include("core.files.api.urls")),
    path("api/v1/", include("core.settings_registry.api.urls")),
    path("api/v1/", include("core.notifications.api.urls")),
    path("api/v1/", include("apps.masterdata.api.urls")),
    path("api/v1/", include("apps.warehouses.api.urls")),
    path("api/v1/", include("apps.imports.api.urls")),
    path("api/v1/", include("apps.inventory.api.urls")),
    path("api/v1/", include("apps.identification.api.urls")),
    path("api/v1/", include("apps.analytics.api.urls")),
    path("api/v1/", include("apps.workflow.api.urls")),
    # Outside /api/v1/: public, and only serves what a short-lived signed token names.
    path("api/files/download/<str:token>/", AttachmentDownloadView.as_view(), name="attachment-download"),
    path("api/reports/download/<str:token>/", ReportDownloadView.as_view(), name="report-download"),
    # FUTURE(1.2+): every module adds its `api/urls.py` here.
]

if settings.API_DOCS_ENABLED:  # dev/test only
    urlpatterns += [
        path(
            "api/schema/",
            SpectacularAPIView.as_view(permission_classes=[AllowAny], authentication_classes=[]),
            name="schema",
        ),
        path(
            "api/docs/",
            SpectacularSwaggerView.as_view(url_name="schema", permission_classes=[AllowAny], authentication_classes=[]),
            name="docs",
        ),
    ]

handler404 = json_404
handler500 = json_500
