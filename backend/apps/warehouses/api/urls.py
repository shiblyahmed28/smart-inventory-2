from typing import Any

from django.urls import path

from . import views

LIST: Any = {"get": "list", "post": "create"}
DETAIL: Any = {"get": "retrieve", "patch": "partial_update", "delete": "destroy"}
REACTIVATE: Any = {"post": "reactivate"}

urlpatterns = [
    path("warehouses/", views.WarehouseViewSet.as_view(LIST), name="warehouse-list"),
    path("warehouses/<uuid:pk>/", views.WarehouseViewSet.as_view(DETAIL), name="warehouse-detail"),
    path("warehouses/<uuid:pk>/reactivate/", views.WarehouseViewSet.as_view(REACTIVATE), name="warehouse-reactivate"),
    path(
        "warehouses/<uuid:pk>/locations/",
        views.WarehouseViewSet.as_view({"get": "locations"}),
        name="warehouse-locations",
    ),
    path("locations/", views.LocationViewSet.as_view(LIST), name="location-list"),
    path("locations/bulk/", views.LocationViewSet.as_view({"post": "bulk"}), name="location-bulk"),
    path("locations/<uuid:pk>/", views.LocationViewSet.as_view(DETAIL), name="location-detail"),
    path("locations/<uuid:pk>/reactivate/", views.LocationViewSet.as_view(REACTIVATE), name="location-reactivate"),
    path("locations/<uuid:pk>/move/", views.LocationViewSet.as_view({"post": "move"}), name="location-move"),
    path("warehouses/<uuid:pk>/team/", views.WarehouseViewSet.as_view({"get": "team"}), name="warehouse-team"),
    path("item-warehouse-policies/", views.ItemWarehousePolicyViewSet.as_view(LIST), name="item-warehouse-policy-list"),
    path(
        "item-warehouse-policies/<uuid:pk>/",
        views.ItemWarehousePolicyViewSet.as_view(DETAIL),
        name="item-warehouse-policy-detail",
    ),
    path("item-type-warehouse-rules/", views.ItemTypeWarehouseRuleViewSet.as_view(LIST), name="type-rule-list"),
    path(
        "item-type-warehouse-rules/<uuid:pk>/",
        views.ItemTypeWarehouseRuleViewSet.as_view(DETAIL),
        name="type-rule-detail",
    ),
    path("location-levels/", views.LocationLevelView.as_view(), name="location-levels"),
]
