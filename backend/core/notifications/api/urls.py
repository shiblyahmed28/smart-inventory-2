from typing import Any

from django.urls import path

from . import views

RULE_DETAIL: Any = {"get": "retrieve", "patch": "partial_update", "delete": "destroy"}
COLLECTION: Any = {"get": "list", "post": "create"}

urlpatterns = [
    path("notifications/", views.NotificationViewSet.as_view({"get": "list"}), name="notification-list"),
    path(
        "notifications/unread-count/",
        views.NotificationViewSet.as_view({"get": "unread_count"}),
        name="notification-unread-count",
    ),
    path(
        "notifications/read-all/", views.NotificationViewSet.as_view({"post": "read_all"}), name="notification-read-all"
    ),
    path(
        "notifications/<uuid:pk>/read/", views.NotificationViewSet.as_view({"post": "read"}), name="notification-read"
    ),
    path("event-types/", views.EventTypeViewSet.as_view({"get": "list"}), name="event-type-list"),
    path("notification-rules/", views.RuleViewSet.as_view(COLLECTION), name="notification-rule-list"),
    path("notification-rules/<uuid:pk>/", views.RuleViewSet.as_view(RULE_DETAIL), name="notification-rule-detail"),
    path(
        "notification-rules/<uuid:pk>/reactivate/",
        views.RuleViewSet.as_view({"post": "reactivate"}),
        name="notification-rule-reactivate",
    ),
    path("notification-templates/", views.TemplateViewSet.as_view(COLLECTION), name="notification-template-list"),
    path(
        "notification-templates/preview/",
        views.TemplateViewSet.as_view({"post": "preview"}),
        name="notification-template-preview",
    ),
    path(
        "notification-templates/<uuid:pk>/",
        views.TemplateViewSet.as_view(RULE_DETAIL),
        name="notification-template-detail",
    ),
    path("notification-deliveries/", views.DeliveryViewSet.as_view({"get": "list"}), name="notification-delivery-list"),
    path(
        "notification-deliveries/<uuid:pk>/",
        views.DeliveryViewSet.as_view({"get": "retrieve"}),
        name="notification-delivery-detail",
    ),
    path(
        "email-config/",
        views.EmailConfigViewSet.as_view({"get": "retrieve", "put": "update"}),
        name="email-config",
    ),
    path("email-config/test/", views.EmailConfigViewSet.as_view({"post": "test"}), name="email-config-test"),
]
