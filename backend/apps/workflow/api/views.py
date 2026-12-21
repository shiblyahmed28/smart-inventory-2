"""Approvals (9.1). Thin: `services/engine.py`, `services/design.py`, `selectors.py`.

The inbox and the answer are open to every member: the engine lets in only who may approve that kind of document in its
warehouse (403 without that permission, 404 outside it)."""

from __future__ import annotations

import uuid
from typing import Any, cast

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.warehouses import selectors as warehouses
from core.accounts.models import User
from core.common.exceptions import NotFoundError
from core.common.idempotency import idempotent
from core.organizations.api.views import OrgScopedViewSet
from core.rbac import selectors as rbac
from core.rbac.api.permissions import ANY_MEMBER

from .. import registry, selectors
from ..models import ApprovalInstance, ApprovalWorkflow
from ..services import design, engine
from . import serializers as s


class WorkflowViewSet(OrgScopedViewSet):
    serializer_class = s.WorkflowSerializer
    queryset = ApprovalWorkflow.objects.none()
    filter_fields = ("document_type", "is_active")
    search_fields = ("name_en", "name_bn")
    ordering_fields = ("document_type", "priority")
    required_permission = {
        "list": design.MANAGE, "retrieve": design.MANAGE, "create": design.MANAGE,
        "partial_update": design.MANAGE, "destroy": design.MANAGE, "reactivate": design.MANAGE,
        "preview": design.MANAGE,
        "resolvers": design.MANAGE,
    }  # fmt: skip

    def _actor(self) -> User:
        return cast(User, self.request.user)

    def scoped_queryset(self, organization: Any) -> Any:
        return selectors.workflows(organization)

    def get_queryset(self) -> Any:
        if getattr(self, "swagger_fake_view", False):
            return ApprovalWorkflow.objects.none()
        organization = self.organization()
        design.ensure_may_manage(self._actor(), organization)
        return selectors.workflows(organization)

    def _respond(self, pk: uuid.UUID, code: int = status.HTTP_200_OK) -> Response:
        workflow = selectors.workflows(self.organization()).get(pk=pk)
        response = Response(s.WorkflowSerializer(workflow).data, status=code)
        response["ETag"] = workflow.etag
        return response

    def list(self, request: Request) -> Response:
        for kind in design.registry.all_types():
            design.ensure_defaults(self.organization(), kind.code)
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        return self.get_paginated_response(s.WorkflowSerializer(page, many=True).data)

    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        if not self.get_queryset().filter(pk=pk).exists():
            raise NotFoundError()
        return self._respond(pk)

    @extend_schema(responses=s.ResolverSerializer(many=True))
    def resolvers(self, request: Request) -> Response:
        design.ensure_may_manage(self._actor(), self.organization())
        return Response(s.ResolverSerializer(cast(Any, registry.resolvers()), many=True).data)

    @extend_schema(request=s.PreviewSerializer, responses=s.PreviewResultSerializer)
    def preview(self, request: Request) -> Response:  # asks nothing of anyone, so no Idempotency-Key
        data = s.PreviewSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        sample = data.validated_data
        organization = self.organization()
        design.ensure_may_manage(self._actor(), organization)
        warehouse = selectors.warehouse(organization, sample["warehouse"])
        if warehouse is None:
            raise NotFoundError()
        requester = sample["requester"]
        info = registry.DocumentInfo(
            number="", title="", version=0, open_for_approval=True, warehouse_id=warehouse.pk,
            requester_id=requester, authors=frozenset({requester} if requester else ()), value=sample["value"],
            category_ids=frozenset(sample["category_ids"]), qty_ratio=sample["qty_ratio"],
        )  # fmt: skip
        chain, auto, steps = engine.preview(self._actor(), organization, sample["document_type"], info)
        return Response(
            {
                "workflow": s.WorkflowSerializer(chain).data if chain else None,
                "auto_approved": auto,
                "steps": s.step_people(steps),
            }
        )

    @extend_schema(request=s.WorkflowInputSerializer, responses={201: s.WorkflowSerializer})
    @idempotent
    def create(self, request: Request) -> Response:
        data = s.WorkflowInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        workflow = design.create_workflow(self._actor(), self.organization(), data.validated_data)
        return self._respond(workflow.pk, status.HTTP_201_CREATED)

    @extend_schema(request=s.WorkflowInputSerializer, responses=s.WorkflowSerializer)
    @idempotent
    def partial_update(self, request: Request, pk: uuid.UUID) -> Response:
        data = s.WorkflowInputSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        changes = dict(data.validated_data)
        body: Any = request.data
        if "steps" in body:
            steps = s.StepInputSerializer(data=body["steps"], many=True)
            steps.is_valid(raise_exception=True)
            changes["steps"] = steps.validated_data
        design.update_workflow(self._actor(), self.organization(), pk, request.headers.get("If-Match"), changes)
        return self._respond(pk)

    @extend_schema(request=None, responses=s.WorkflowSerializer)
    @idempotent
    def destroy(self, request: Request, pk: uuid.UUID) -> Response:
        design.set_active(self._actor(), self.organization(), pk, False)
        return self._respond(pk)

    @extend_schema(request=None, responses=s.WorkflowSerializer)
    @idempotent
    def reactivate(self, request: Request, pk: uuid.UUID) -> Response:
        design.set_active(self._actor(), self.organization(), pk, True)
        return self._respond(pk)


class ApprovalViewSet(OrgScopedViewSet):
    serializer_class = s.InstanceSerializer
    queryset = ApprovalInstance.objects.none()
    required_permission = {
        "inbox": ANY_MEMBER, "retrieve": ANY_MEMBER, "create": ANY_MEMBER, "act": ANY_MEMBER, "document": ANY_MEMBER,
        "delegates": ANY_MEMBER,
    }  # fmt: skip

    def _actor(self) -> User:
        return cast(User, self.request.user)

    def _respond(self, pk: uuid.UUID, code: int = status.HTTP_200_OK) -> Response:
        instance = selectors.visible(self._actor(), self.organization()).filter(pk=pk).first()
        if instance is None:
            raise NotFoundError()
        context = self.get_serializer_context()
        return Response(s.InstanceDetailSerializer(instance, context=context).data, status=code)

    _inbox_query = [OpenApiParameter(name, int) for name in ("page", "page_size")]

    @extend_schema(
        parameters=[*_inbox_query, OpenApiParameter("document_type", str)],
        responses=s.InstanceSerializer(many=True),
    )
    def inbox(self, request: Request) -> Response:
        rows = selectors.inbox(self._actor(), self.organization())
        if wanted := request.query_params.get("document_type"):
            rows = rows.filter(document_type=wanted)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(s.InstanceSerializer(page, many=True).data)

    @extend_schema(parameters=[s.DocumentQuerySerializer], responses=s.DocumentApprovalsSerializer)
    def document(self, request: Request) -> Response:
        """One document's approvals, those the caller may see, newest first; and whether it needs one at all."""
        query = s.DocumentQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        kind = registry.get(query.validated_data["document_type"])
        if kind is None:
            raise design.invalid("document_type", "Unknown kind of document.", "অজানা ধরনের ডকুমেন্ট।")
        organization = self.organization()
        rows = selectors.visible(self._actor(), organization).filter(
            document_type=kind.code, document_id=query.validated_data["document_id"]
        )
        found = s.InstanceDetailSerializer(rows.order_by("-id")[:20], many=True, context=self.get_serializer_context())
        warehouse = query.validated_data["warehouse"]
        self._ensure_warehouse(organization, kind, warehouse, seen=bool(found.data))
        return Response({"needs_approval": kind.required(organization, warehouse), "results": found.data})

    def _ensure_warehouse(self, organization: Any, kind: Any, warehouse: uuid.UUID, *, seen: bool) -> None:
        """A store of the organization; where a store's setting decides (adjustment, transfer), one the caller works
        with, unless there is an approval here they may see anyway."""
        if not warehouses.warehouses_in_scope(organization, None).filter(pk=warehouse).exists():
            raise NotFoundError()
        if seen or kind.required is registry.always:
            return
        codes = (kind.submit_permission, kind.approve_permission, "inventory.stock.view")
        actor = self._actor()
        if not any(rbac.effective_scope(actor, organization, x).includes_warehouse(warehouse) for x in codes):
            raise NotFoundError()

    @extend_schema(responses=s.InstanceDetailSerializer)
    def retrieve(self, request: Request, pk: uuid.UUID) -> Response:
        return self._respond(pk)

    @extend_schema(request=s.SubmitSerializer, responses={201: s.InstanceDetailSerializer})
    @idempotent
    def create(self, request: Request) -> Response:
        data = s.SubmitSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        instance = engine.submit(
            self._actor(), self.organization(), data.validated_data["document_type"],
            data.validated_data["document_id"],
        )  # fmt: skip
        return self._respond(instance.pk, status.HTTP_201_CREATED)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def delegates(self, request: Request, pk: uuid.UUID) -> Response:
        found = engine.delegates(self._actor(), self.organization(), pk)
        return Response({"results": [{"id": str(u.pk), "name": u.display_name} for u in found]})

    @extend_schema(request=s.ActSerializer, responses=s.InstanceDetailSerializer)
    @idempotent
    def act(self, request: Request, pk: uuid.UUID) -> Response:
        data = s.ActSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        answer = data.validated_data
        instance = engine.act(
            self._actor(), self.organization(), pk, answer["action"], answer["comment"], answer["delegate_to"]
        )
        # a delegator may no longer see it through the step, but still does through their permission
        return self._respond(instance.pk)
