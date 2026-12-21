from typing import Any

from django.urls import path

from . import views

LIST_CREATE: Any = {"get": "list", "post": "create"}
DETAIL: Any = {"get": "retrieve", "patch": "partial_update", "delete": "destroy"}


def resource(prefix: str, name: str, viewset: Any, *, actions: tuple[str, ...] = ()) -> list:
    routes = [
        path(f"{prefix}/", viewset.as_view(LIST_CREATE), name=f"{name}-list"),
        path(f"{prefix}/<uuid:pk>/", viewset.as_view(DETAIL), name=f"{name}-detail"),
    ]
    for action in actions:
        routes.append(path(f"{prefix}/<uuid:pk>/{action}/", viewset.as_view({"post": action}), name=f"{name}-{action}"))
    return routes


urlpatterns = [
    *resource("organizations", "organization", views.OrganizationViewSet, actions=("reactivate",)),
    path("org-units/tree/", views.OrgUnitTreeView.as_view(), name="org-unit-tree"),
    *resource("org-units", "org-unit", views.OrgUnitViewSet, actions=("move", "reactivate")),
    *resource("cost-centres", "cost-centre", views.CostCentreViewSet, actions=("reactivate",)),
    path("fiscal-years/", views.FiscalYearViewSet.as_view(LIST_CREATE), name="fiscal-year-list"),
    path("fiscal-years/<uuid:pk>/", views.FiscalYearViewSet.as_view({"get": "retrieve"}), name="fiscal-year-detail"),
    *resource("memberships", "membership", views.MembershipViewSet, actions=("reactivate",)),
]
