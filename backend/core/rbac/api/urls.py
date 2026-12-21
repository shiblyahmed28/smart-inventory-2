from typing import Any

from django.urls import path

from .views import PermissionViewSet, RoleAssignmentViewSet, RoleViewSet

LIST_CREATE: Any = {"get": "list", "post": "create"}
DETAIL: Any = {"get": "retrieve", "patch": "partial_update", "delete": "destroy"}

urlpatterns = [
    path("permissions/", PermissionViewSet.as_view({"get": "list"}), name="permission-list"),
    path("roles/", RoleViewSet.as_view(LIST_CREATE), name="role-list"),
    path("roles/<uuid:pk>/", RoleViewSet.as_view(DETAIL), name="role-detail"),
    path("roles/<uuid:pk>/reactivate/", RoleViewSet.as_view({"post": "reactivate"}), name="role-reactivate"),
    path(
        "roles/<uuid:pk>/permissions/",
        RoleViewSet.as_view({"get": "permissions_list", "put": "permissions_replace"}),
        name="role-permissions",
    ),
    path("role-assignments/", RoleAssignmentViewSet.as_view(LIST_CREATE), name="role-assignment-list"),
    path("role-assignments/<uuid:pk>/", RoleAssignmentViewSet.as_view(DETAIL), name="role-assignment-detail"),
]
