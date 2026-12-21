from django.urls import path

from . import report_views, snapshot_views, views

urlpatterns = [
    path("dashboards/", views.DashboardViewSet.as_view({"get": "list"}), name="dashboard-list"),
    path(
        "dashboards/<str:code>/layout/",
        views.DashboardViewSet.as_view({"patch": "save", "delete": "reset"}),
        name="dashboard-layout",
    ),
    path(
        "dashboards/<str:code>/role-layout/",
        views.DashboardViewSet.as_view({"patch": "save_role"}),
        name="dashboard-role-layout",
    ),
    path(
        "dashboard-widgets/<str:code>/data/", views.WidgetViewSet.as_view({"get": "data"}), name="dashboard-widget-data"
    ),
    path("reports/", report_views.ReportViewSet.as_view({"get": "list"}), name="report-list"),
    path("reports/<str:code>/data/", report_views.ReportViewSet.as_view({"post": "data"}), name="report-data"),
    path("reports/<str:code>/export/", report_views.ReportViewSet.as_view({"post": "export"}), name="report-export"),
    path(
        "reports/<str:code>/access/",
        report_views.ReportAccessViewSet.as_view({"get": "list", "patch": "partial_update"}),
        name="report-access",
    ),
    path(
        "report-executions/",
        report_views.ReportExecutionViewSet.as_view({"get": "list"}),
        name="report-execution-list",
    ),
    path(
        "report-executions/<uuid:pk>/",
        report_views.ReportExecutionViewSet.as_view({"get": "retrieve"}),
        name="report-execution-detail",
    ),
    path(
        "report-executions/<uuid:pk>/download-url/",
        report_views.ReportExecutionViewSet.as_view({"post": "download_url"}),
        name="report-execution-download-url",
    ),
    path(
        "saved-reports/",
        report_views.SavedReportViewSet.as_view({"get": "list", "post": "create"}),
        name="saved-report-list",
    ),
    path(
        "saved-reports/<uuid:pk>/",
        report_views.SavedReportViewSet.as_view({"delete": "destroy"}),
        name="saved-report-detail",
    ),
    path("snapshots/", snapshot_views.SnapshotViewSet.as_view({"get": "list"}), name="snapshot-list"),
    path(
        "snapshots/<uuid:pk>/lines/",
        snapshot_views.SnapshotViewSet.as_view({"get": "lines"}),
        name="snapshot-lines",
    ),
    path(
        "snapshots/<uuid:pk>/statement/",
        snapshot_views.SnapshotViewSet.as_view({"get": "statement"}),
        name="snapshot-statement",
    ),
    path("search/", snapshot_views.SearchViewSet.as_view({"get": "list"}), name="search"),
]
