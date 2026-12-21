from typing import Any

from django.urls import path

from . import custody_views, requisition_views, views

_item: Any = {"get": "retrieve", "patch": "partial_update", "delete": "destroy"}

urlpatterns = [
    path(
        "approval-workflows/",
        views.WorkflowViewSet.as_view({"get": "list", "post": "create"}),
        name="approval-workflow-list",
    ),
    path(
        "approval-workflows/resolvers/",
        views.WorkflowViewSet.as_view({"get": "resolvers"}),
        name="approval-resolvers",
    ),
    path(
        "approval-workflows/preview/",
        views.WorkflowViewSet.as_view({"post": "preview"}),
        name="approval-workflow-preview",
    ),
    path("approval-workflows/<uuid:pk>/", views.WorkflowViewSet.as_view(_item), name="approval-workflow-detail"),
    path(
        "approval-workflows/<uuid:pk>/reactivate/",
        views.WorkflowViewSet.as_view({"post": "reactivate"}),
        name="approval-workflow-reactivate",
    ),
    path("approvals/", views.ApprovalViewSet.as_view({"post": "create"}), name="approval-list"),
    path("approvals/inbox/", views.ApprovalViewSet.as_view({"get": "inbox"}), name="approval-inbox"),
    path("approvals/document/", views.ApprovalViewSet.as_view({"get": "document"}), name="approval-document"),
    path("approvals/<uuid:pk>/", views.ApprovalViewSet.as_view({"get": "retrieve"}), name="approval-detail"),
    path("approvals/<uuid:pk>/delegates/", views.ApprovalViewSet.as_view({"get": "delegates"}), name="delegates"),
    path("approvals/<uuid:pk>/act/", views.ApprovalViewSet.as_view({"post": "act"}), name="approval-act"),
    path(
        "requisitions/",
        requisition_views.RequisitionViewSet.as_view({"get": "list", "post": "create"}),
        name="requisition-list",
    ),
    path("requisitions/stores/", requisition_views.RequisitionViewSet.as_view({"get": "stores"}), name="stores"),
    path(
        "requisitions/<uuid:pk>/",
        requisition_views.RequisitionViewSet.as_view({"get": "retrieve", "patch": "partial_update"}),
        name="requisition-detail",
    ),
    path(
        "requisitions/<uuid:pk>/submit/",
        requisition_views.RequisitionViewSet.as_view({"post": "submit"}),
        name="requisition-submit",
    ),
    path(
        "requisitions/<uuid:pk>/cancel/",
        requisition_views.RequisitionViewSet.as_view({"post": "cancel"}),
        name="requisition-cancel",
    ),
    *[
        path(
            f"requisitions/<uuid:pk>/{url}/",
            requisition_views.RequisitionViewSet.as_view({"post": action}),
            name=f"requisition-{url}",
        )
        for url, action in (
            ("issue", "issue"),
            ("reserve", "reserve"),
            ("handover-code", "handover_code"),
            ("handover", "handover"),
            ("slot", "slot"),
            ("quantities", "quantities"),
        )
    ],
    path(
        "requisitions/<uuid:pk>/note/",
        requisition_views.RequisitionViewSet.as_view({"get": "note"}),
        name="requisition-note",
    ),
    path(
        "collection-slots/",
        requisition_views.CollectionSlotViewSet.as_view({"get": "list", "post": "create"}),
        name="collection-slot-list",
    ),
    path(
        "collection-slots/<uuid:pk>/",
        requisition_views.CollectionSlotViewSet.as_view({"delete": "destroy"}),
        name="collection-slot-detail",
    ),
    path("custody/", custody_views.CustodyViewSet.as_view({"get": "list"}), name="custody-list"),
    path("custody/mine/", custody_views.CustodyViewSet.as_view({"get": "mine"}), name="custody-mine"),
    path("custody/clearance/", custody_views.CustodyViewSet.as_view({"get": "clearance"}), name="custody-clearance"),
    path("custody/<uuid:pk>/", custody_views.CustodyViewSet.as_view({"get": "retrieve"}), name="custody-detail"),
    path(
        "custody/<uuid:pk>/transfer/",
        custody_views.CustodyViewSet.as_view({"post": "transfer"}),
        name="custody-transfer",
    ),
    path(
        "custody/<uuid:pk>/write-off/",
        custody_views.CustodyViewSet.as_view({"post": "write_off"}),
        name="custody-write-off",
    ),
    path(
        "entitlements/",
        requisition_views.EntitlementViewSet.as_view({"get": "list", "post": "create"}),
        name="entitlement-list",
    ),
    path("entitlements/<uuid:pk>/", requisition_views.EntitlementViewSet.as_view(_item), name="entitlement-detail"),
    path(
        "entitlements/<uuid:pk>/reactivate/",
        requisition_views.EntitlementViewSet.as_view({"post": "reactivate"}),
        name="entitlement-reactivate",
    ),
]
