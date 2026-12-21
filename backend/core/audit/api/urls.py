from django.urls import path

from . import views

urlpatterns = [
    path("audit-logs/", views.AuditLogViewSet.as_view({"get": "list"}), name="audit-log-list"),
    path("audit-logs/<uuid:pk>/", views.AuditLogViewSet.as_view({"get": "retrieve"}), name="audit-log-detail"),
    path("login-events/", views.LoginEventViewSet.as_view({"get": "list"}), name="login-event-list"),
    path("sessions/", views.SessionViewSet.as_view({"get": "list"}), name="session-list"),
    path(
        "sessions/<uuid:pk>/force-logout/",
        views.SessionViewSet.as_view({"post": "force_logout"}),
        name="session-force-logout",
    ),
    path(
        "users/<uuid:pk>/force-logout/",
        views.UserForceLogoutViewSet.as_view({"post": "force_logout"}),
        name="user-force-logout",
    ),
    path("me/sessions/", views.MySessionViewSet.as_view({"get": "list"}), name="my-session-list"),
    path("me/sessions/<uuid:pk>/end/", views.MySessionViewSet.as_view({"post": "end"}), name="my-session-end"),
    path("me/login-events/", views.MyLoginEventViewSet.as_view({"get": "list"}), name="my-login-event-list"),
]
