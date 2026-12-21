from typing import Any

from django.urls import URLPattern, path

from . import views


def _sessions(prefix: str, view: Any, extra: bool) -> list[URLPattern]:
    line = {"delete": "remove_line"} | ({"patch": "change_line"} if extra else {})
    return [
        path(f"{prefix}/", view.as_view({"get": "list", "post": "create"}), name=f"{prefix}-list"),
        path(
            f"{prefix}/<uuid:pk>/",
            view.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
            name=f"{prefix}-detail",
        ),
        path(f"{prefix}/<uuid:pk>/scans/", view.as_view({"post": "scan"}), name=f"{prefix}-scans"),
        path(f"{prefix}/<uuid:pk>/lines/<uuid:line_id>/", view.as_view(line), name=f"{prefix}-line"),
        path(f"{prefix}/<uuid:pk>/post/", view.as_view({"post": "post_session"}), name=f"{prefix}-post"),
    ]


urlpatterns = [
    *_sessions("mass-stock-in", views.MassStockInViewSet, True),
    *_sessions("mass-stock-out", views.MassStockOutViewSet, False),
    path(
        "label-templates/",
        views.TemplateViewSet.as_view({"get": "list", "post": "create"}),
        name="label-template-list",
    ),
    path(
        "label-templates/<uuid:pk>/",
        views.TemplateViewSet.as_view({"get": "retrieve", "patch": "partial_update"}),
        name="label-template-detail",
    ),
    path(
        "identification-policies/",
        views.PolicyViewSet.as_view({"get": "list", "post": "create"}),
        name="identification-policy-list",
    ),
    path(
        "identification-policies/<uuid:pk>/",
        views.PolicyViewSet.as_view({"delete": "destroy"}),
        name="identification-policy-detail",
    ),
    path("scan/resolve/", views.ScanViewSet.as_view({"post": "resolve"}), name="scan-resolve"),
    path("labels/print/", views.LabelViewSet.as_view({"post": "print_labels"}), name="label-print"),
    path("labels/preview/", views.LabelViewSet.as_view({"post": "preview"}), name="label-preview"),
    path("labels/jobs/", views.JobViewSet.as_view({"get": "list"}), name="label-job-list"),
]
