from typing import Any

from django.urls import path

from . import views

LIST: Any = {"get": "list", "post": "create"}
DETAIL: Any = {"get": "retrieve", "patch": "partial_update", "delete": "destroy"}
REACTIVATE: Any = {"post": "reactivate"}

urlpatterns = [
    path("categories/tree/", views.CategoryTreeView.as_view(), name="category-tree"),
    path("categories/<uuid:pk>/move/", views.CategoryViewSet.as_view({"post": "move"}), name="category-move"),
]
for route, name, viewset in (
    ("uoms", "uom", views.UOMViewSet),
    ("uom-conversions", "uom-conversion", views.ConversionViewSet),
    ("categories", "category", views.CategoryViewSet),
    ("item-types", "item-type", views.ItemTypeViewSet),
    ("brands", "brand", views.BrandViewSet),
    ("manufacturers", "manufacturer", views.ManufacturerViewSet),
    ("items", "item", views.ItemViewSet),
    ("custom-fields", "custom-field", views.CustomFieldViewSet),
    ("suppliers", "supplier", views.SupplierViewSet),
    ("parties", "party", views.PartyViewSet),
):
    urlpatterns += [
        path(f"{route}/", viewset.as_view(LIST), name=f"{name}-list"),
        path(f"{route}/<uuid:pk>/", viewset.as_view(DETAIL), name=f"{name}-detail"),
        path(f"{route}/<uuid:pk>/reactivate/", viewset.as_view(REACTIVATE), name=f"{name}-reactivate"),
    ]
