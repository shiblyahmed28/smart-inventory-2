from django.urls import URLPattern, path
from rest_framework.viewsets import GenericViewSet

from . import views, views_documents, views_pools, views_reference, views_stock, views_transfers, views_units

UnitViews = views_units.UnitViewSet


def document_urls(prefix: str, name: str, viewset: type[GenericViewSet]) -> list[URLPattern]:
    return [
        path(f"{prefix}/", viewset.as_view({"get": "list", "post": "create"}), name=f"{name}-list"),
        path(
            f"{prefix}/<uuid:pk>/",
            viewset.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
            name=f"{name}-detail",
        ),
        path(f"{prefix}/<uuid:pk>/post/", viewset.as_view({"post": "post_document"}), name=f"{name}-post"),
    ]


urlpatterns = [
    path("stock/", views_stock.StockViewSet.as_view({"get": "list"}), name="stock-list"),
    path("stock/available/", views_stock.StockViewSet.as_view({"get": "available"}), name="stock-available"),
    path("movements/", views_stock.MovementViewSet.as_view({"get": "list"}), name="movement-list"),
    path("items/<uuid:pk>/bin-card/", views_stock.BinCardViewSet.as_view({"get": "retrieve"}), name="item-bin-card"),
    path("transactions/", views_stock.TransactionViewSet.as_view({"get": "list"}), name="transaction-list"),
    path(
        "transactions/<uuid:pk>/",
        views_stock.TransactionViewSet.as_view({"get": "retrieve"}),
        name="transaction-detail",
    ),
    path(
        "transactions/<uuid:pk>/reverse/",
        views_stock.TransactionViewSet.as_view({"post": "reverse"}),
        name="transaction-reverse",
    ),
    path("opening-stock/", views_stock.OpeningStockViewSet.as_view({"post": "create"}), name="opening-stock"),
    path("item-valuations/", views.ItemValuationViewSet.as_view({"get": "list"}), name="item-valuation-list"),
    path(
        "item-valuations/<uuid:pk>/",
        views.ItemValuationViewSet.as_view({"get": "retrieve"}),
        name="item-valuation-detail",
    ),
    path("lots/", views_units.LotViewSet.as_view({"get": "list", "post": "create"}), name="lot-list"),
    path(
        "lots/<uuid:pk>/",
        views_units.LotViewSet.as_view({"get": "retrieve", "patch": "partial_update"}),
        name="lot-detail",
    ),
    path("units/", views_units.UnitViewSet.as_view({"get": "list"}), name="unit-list"),
    path("units/<uuid:pk>/", views_units.UnitViewSet.as_view({"get": "retrieve"}), name="unit-detail"),
    path("units/<uuid:pk>/children/", UnitViews.as_view({"get": "children"}), name="unit-children"),
    path("units/<uuid:pk>/history/", UnitViews.as_view({"get": "history"}), name="unit-history"),
    path("units/<uuid:pk>/attach/", UnitViews.as_view({"post": "attach"}), name="unit-attach"),
    path("units/<uuid:pk>/detach/", UnitViews.as_view({"post": "detach"}), name="unit-detach"),
    path(
        "identifiers/",
        views_units.IdentifierViewSet.as_view({"get": "list", "post": "create"}),
        name="identifier-list",
    ),
    path(
        "identifiers/<uuid:pk>/", views_units.IdentifierViewSet.as_view({"get": "retrieve"}), name="identifier-detail"
    ),
    path(
        "identifiers/<uuid:pk>/deactivate/",
        views_units.IdentifierViewSet.as_view({"post": "deactivate"}),
        name="identifier-deactivate",
    ),
]
urlpatterns += document_urls("stock-in", "stock-in", views_documents.StockInViewSet)
urlpatterns += document_urls("stock-out", "stock-out", views_documents.StockOutViewSet)
urlpatterns += document_urls("returns", "return", views_documents.ReturnViewSet)
urlpatterns += [
    path(
        "returns/<uuid:pk>/inspect/", views_documents.ReturnViewSet.as_view({"post": "inspect"}), name="return-inspect"
    )
]
urlpatterns += document_urls("adjustments", "adjustment", views_documents.AdjustmentViewSet)
urlpatterns += document_urls("status-changes", "status-change", views_documents.StatusChangeViewSet)
urlpatterns += document_urls("pool-moves", "pool-move", views_documents.PoolMoveViewSet)
for prefix, name, viewset in (
    ("stock-pools", "stock-pool", views_pools.PoolViewSet),
    ("stock-grades", "stock-grade", views_pools.GradeViewSet),
):
    urlpatterns += [
        path(f"{prefix}/", viewset.as_view({"get": "list", "post": "create"}), name=f"{name}-list"),
        path(
            f"{prefix}/<uuid:pk>/",
            viewset.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
            name=f"{name}-detail",
        ),
        path(f"{prefix}/<uuid:pk>/reactivate/", viewset.as_view({"post": "reactivate"}), name=f"{name}-reactivate"),
    ]
urlpatterns += [
    path(
        "items/<uuid:pk>/pools/",
        views_pools.ItemPoolViewSet.as_view({"get": "retrieve", "put": "update"}),
        name="item-pools",
    ),
]
urlpatterns += [
    path(
        "inventory-statuses/",
        views_reference.ReferenceViewSet.as_view({"get": "statuses"}),
        name="inventory-status-list",
    ),
    path(
        "adjustment-reasons/",
        views_reference.ReferenceViewSet.as_view({"get": "reasons"}),
        name="adjustment-reason-list",
    ),
    path("location-usage/", views_reference.LocationUsageViewSet.as_view({"get": "list"}), name="location-usage"),
]

Transfers = views_transfers.TransferViewSet
Reservations = views_transfers.ReservationViewSet
ReorderEvents = views_transfers.ReorderEventViewSet
urlpatterns += [
    path("stock-transfers/", Transfers.as_view({"get": "list", "post": "create"}), name="transfer-list"),
    path("stock-transfers/destinations/", Transfers.as_view({"get": "destinations"}), name="transfer-destinations"),
    path("stock-transfers/in-transit/", Transfers.as_view({"get": "in_transit"}), name="transfer-in-transit"),
    path(
        "stock-transfers/<uuid:pk>/",
        Transfers.as_view({"get": "retrieve", "patch": "partial_update"}),
        name="transfer-detail",
    ),
    *[
        path(f"stock-transfers/<uuid:pk>/{route}/", Transfers.as_view({"post": name}), name=f"transfer-{route}")
        for route, name in (
            ("approve", "approve"),
            ("dispatch", "dispatch_goods"),
            ("receive", "receive"),
            ("resolve-discrepancy", "resolve_discrepancy"),
            ("cancel", "cancel"),
        )
    ],
    path("reservations/", Reservations.as_view({"get": "list", "post": "create"}), name="reservation-list"),
    path("reservations/<uuid:pk>/release/", Reservations.as_view({"post": "release"}), name="reservation-release"),
    path("reorder-events/", ReorderEvents.as_view({"get": "list"}), name="reorder-event-list"),
    path(
        "reorder-events/<uuid:pk>/acknowledge/",
        ReorderEvents.as_view({"post": "acknowledge"}),
        name="reorder-event-acknowledge",
    ),
]
