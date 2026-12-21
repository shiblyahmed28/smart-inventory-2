from typing import Any

from django.urls import path

from . import views

TERM_DETAIL: Any = {"get": "retrieve", "patch": "partial_update", "delete": "destroy"}

urlpatterns = [
    path("settings/", views.SettingViewSet.as_view({"get": "list"}), name="setting-list"),
    path(
        "settings/<str:key>/", views.SettingViewSet.as_view({"get": "retrieve", "put": "update"}), name="setting-detail"
    ),
    path("display-settings/", views.DisplaySettingsViewSet.as_view({"get": "list"}), name="display-settings"),
    path("feature-flags/", views.FeatureFlagViewSet.as_view({"get": "list"}), name="feature-flag-list"),
    path("feature-flags/<str:key>/", views.FeatureFlagViewSet.as_view({"put": "update"}), name="feature-flag-detail"),
    path("terminology/", views.TerminologyViewSet.as_view({"get": "list", "post": "create"}), name="terminology-list"),
    path("terminology/<uuid:pk>/", views.TerminologyViewSet.as_view(TERM_DETAIL), name="terminology-detail"),
    path(
        "number-series/",
        views.NumberSeriesViewSet.as_view({"get": "list", "post": "create"}),
        name="number-series-list",
    ),
    path(
        "number-series/<uuid:pk>/",
        views.NumberSeriesViewSet.as_view({"get": "retrieve", "patch": "partial_update"}),
        name="number-series-detail",
    ),
]
