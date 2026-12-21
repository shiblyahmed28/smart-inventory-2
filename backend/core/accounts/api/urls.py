from typing import Any

from django.urls import path

from .views import EmployeeViewSet, MePreferencesView, MeView, UserViewSet

LIST_CREATE: Any = {"get": "list", "post": "create"}
USER_DETAIL: Any = {"get": "retrieve", "patch": "partial_update"}
EMPLOYEE_DETAIL: Any = {"get": "retrieve", "patch": "partial_update", "delete": "destroy"}

urlpatterns = [
    path("me/", MeView.as_view(), name="me"),
    path("me/preferences/", MePreferencesView.as_view(), name="me-preferences"),
    path("users/", UserViewSet.as_view(LIST_CREATE), name="user-list"),
    path("users/<uuid:pk>/", UserViewSet.as_view(USER_DETAIL), name="user-detail"),
    path(
        "users/<uuid:pk>/effective-access/",
        UserViewSet.as_view({"get": "effective_access"}),
        name="user-effective-access",
    ),
    path("users/<uuid:pk>/deactivate/", UserViewSet.as_view({"post": "deactivate"}), name="user-deactivate"),
    path("users/<uuid:pk>/reactivate/", UserViewSet.as_view({"post": "reactivate"}), name="user-reactivate"),
    path(
        "users/<uuid:pk>/reset-password/", UserViewSet.as_view({"post": "reset_password"}), name="user-reset-password"
    ),
    path("employees/", EmployeeViewSet.as_view(LIST_CREATE), name="employee-list"),
    path("employees/<uuid:pk>/", EmployeeViewSet.as_view(EMPLOYEE_DETAIL), name="employee-detail"),
    path(
        "employees/<uuid:pk>/reactivate/", EmployeeViewSet.as_view({"post": "reactivate"}), name="employee-reactivate"
    ),
]
