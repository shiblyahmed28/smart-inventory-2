"""Thin views: parse, call a service or selector, serialize. No business rules here."""

from __future__ import annotations

from typing import Any, cast

from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from core.accounts.models import User
from core.common.exceptions import ValidationFailed
from core.rbac.api.permissions import ANY_MEMBER, RequiresPermission, ScopedQuerysetMixin

from .. import selectors, services
from ..context import current_organization
from ..models import CostCentre, FiscalYear, Organization, OrganizationMembership, OrgUnit
from ..permissions import MANAGE_ORGANIZATION, MANAGE_UNIT, OrganizationAccess
from . import serializers as s


def _actor(request: Request) -> User:
    return cast(User, request.user)


def _validated(serializer_class: type[Any], request: Request, *, partial: bool = False) -> dict[str, Any]:
    serializer = serializer_class(data=request.data, partial=partial)
    try:
        serializer.is_valid(raise_exception=True)
    except ValidationError:
        raise
    return dict(serializer.validated_data)


class OrganizationViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, GenericViewSet
):
    """Organizations the caller can see. Reading needs no organization header: the organization is the object."""

    permission_classes = [OrganizationAccess]
    serializer_class = s.OrganizationSerializer
    queryset = Organization.objects.none()
    filter_fields = ("code", "is_active")
    search_fields = ("code", "name_en", "name_bn")
    ordering_fields = ("code", "name_en", "created_at")
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self) -> Any:
        if getattr(self, "swagger_fake_view", False):
            return Organization.objects.none()
        return selectors.organizations_visible_to(_actor(self.request))

    def get_serializer_class(self) -> Any:
        return (
            s.OrganizationUpdateSerializer if self.action in ("partial_update", "update") else s.OrganizationSerializer
        )

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        organization = services.create_organization(_actor(request), _validated(s.OrganizationSerializer, request))
        return Response(s.OrganizationSerializer(organization).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.OrganizationUpdateSerializer, request, partial=True)
        organization = services.update_organization(_actor(request), self.get_object(), data)
        return Response(s.OrganizationSerializer(organization).data)

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Deactivates (masters are never deleted)."""
        organization = services.set_organization_active(_actor(request), self.get_object(), False)
        return Response(s.OrganizationSerializer(organization).data)

    @extend_schema(request=None, responses=s.OrganizationSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        organization = services.set_organization_active(_actor(request), self.get_object(), True)
        return Response(s.OrganizationSerializer(organization).data)


class OrgScopedViewSet(ScopedQuerysetMixin, GenericViewSet):
    """Base for tables owned by the active organization: the queryset always starts from `request.organization`, then
    narrows to the caller's scope. Subclasses declare `required_permission` (and `scope_field` where it applies)."""

    permission_classes = [RequiresPermission]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def organization(self) -> Organization:
        return current_organization(self.request)

    def scoped_queryset(self, organization: Organization) -> Any:
        raise NotImplementedError

    def get_queryset(self) -> Any:
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none() if self.queryset is not None else []
        return self.apply_scope(self.scoped_queryset(self.organization()))


class OrgUnitViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    serializer_class = s.OrgUnitSerializer
    queryset = OrgUnit.objects.none()
    filter_fields = ("code", "type", "parent", "is_active")
    search_fields = ("code", "name_en", "name_bn")
    ordering_fields = ("code", "name_en")
    # Reading the structure is for every member (pickers everywhere); changing it needs the permission, inside scope.
    required_permission = {
        "list": ANY_MEMBER, "retrieve": ANY_MEMBER, "create": MANAGE_UNIT, "partial_update": MANAGE_UNIT,
        "destroy": MANAGE_UNIT, "reactivate": MANAGE_UNIT, "move": MANAGE_UNIT,
    }  # fmt: skip
    scope_field = "id"

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.org_units(organization)

    def get_serializer_class(self) -> Any:
        return s.OrgUnitUpdateSerializer if self.action in ("partial_update", "update") else s.OrgUnitSerializer

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.OrgUnitSerializer, request)
        self.ensure_unit_in_scope(data.get("parent"), "parent")  # a new unit goes under a unit the caller reaches
        unit = services.create_org_unit(_actor(request), self.organization(), data)
        return Response(s.OrgUnitSerializer(unit).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.OrgUnitUpdateSerializer, request, partial=True)
        return Response(s.OrgUnitSerializer(services.update_org_unit(_actor(request), self.get_object(), data)).data)

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        unit = services.set_org_unit_active(_actor(request), self.get_object(), False)
        return Response(s.OrgUnitSerializer(unit).data)

    @extend_schema(request=None, responses=s.OrgUnitSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        unit = services.set_org_unit_active(_actor(request), self.get_object(), True)
        return Response(s.OrgUnitSerializer(unit).data)

    @extend_schema(request=s.OrgUnitMoveSerializer, responses=s.OrgUnitSerializer)
    @action(detail=True, methods=["post"])
    def move(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.OrgUnitMoveSerializer, request)
        self.ensure_unit_in_scope(data["parent"], "parent")
        unit = services.move_org_unit(_actor(request), self.get_object(), data["parent"])
        return Response(s.OrgUnitSerializer(unit).data)


class OrgUnitTreeView(GenericAPIView):
    """The whole unit tree of the active organization (nested `children`)."""

    permission_classes = [RequiresPermission]
    required_permission = ANY_MEMBER
    serializer_class = s.OrgUnitNodeSerializer
    pagination_class = None

    @extend_schema(responses=s.OrgUnitNodeSerializer(many=True))
    def get(self, request: Request) -> Response:
        include_inactive = request.query_params.get("include_inactive") in ("1", "true")
        return Response(selectors.org_unit_tree(current_organization(request), include_inactive=include_inactive))


class CostCentreViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    serializer_class = s.CostCentreSerializer
    queryset = CostCentre.objects.none()
    filter_fields = ("code", "org_unit", "is_active")
    search_fields = ("code", "name_en", "name_bn")
    ordering_fields = ("code", "name_en")
    scope_field = "org_unit_id"  # writes stay inside the caller's units (reads are for every member: no scope applies)
    required_permission = {
        "list": ANY_MEMBER, "retrieve": ANY_MEMBER, "create": MANAGE_UNIT, "partial_update": MANAGE_UNIT,
        "destroy": MANAGE_UNIT, "reactivate": MANAGE_UNIT,
    }  # fmt: skip

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.cost_centres(organization)

    def get_serializer_class(self) -> Any:
        return s.CostCentreUpdateSerializer if self.action in ("partial_update", "update") else s.CostCentreSerializer

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        self.ensure_unit_in_scope(_validated(s.CostCentreSerializer, request).get("org_unit"), "org_unit")
        centre = services.create_cost_centre(
            _actor(request), self.organization(), _validated(s.CostCentreSerializer, request)
        )
        return Response(s.CostCentreSerializer(centre).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.CostCentreUpdateSerializer, request, partial=True)
        centre = self.get_object()
        if "org_unit" in data:
            self.ensure_unit_in_scope(data["org_unit"], "org_unit")
        return Response(s.CostCentreSerializer(services.update_cost_centre(_actor(request), centre, data)).data)

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(
            s.CostCentreSerializer(services.set_cost_centre_active(_actor(request), self.get_object(), False)).data
        )

    @extend_schema(request=None, responses=s.CostCentreSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(
            s.CostCentreSerializer(services.set_cost_centre_active(_actor(request), self.get_object(), True)).data
        )


class FiscalYearViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, OrgScopedViewSet):
    serializer_class = s.FiscalYearSerializer
    queryset = FiscalYear.objects.none()
    filter_fields = ("code", "is_closed")
    ordering_fields = ("start_date", "code")
    required_permission = {"list": ANY_MEMBER, "retrieve": ANY_MEMBER, "create": MANAGE_ORGANIZATION}
    http_method_names = ["get", "post", "head", "options"]

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.fiscal_years(organization)

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        year = services.create_fiscal_year(
            _actor(request), self.organization(), _validated(s.FiscalYearSerializer, request)
        )
        return Response(s.FiscalYearSerializer(year).data, status=status.HTTP_201_CREATED)


class MembershipViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, OrgScopedViewSet
):
    """Who belongs to the active organization."""

    serializer_class = s.MembershipSerializer
    queryset = OrganizationMembership.objects.none()
    filter_fields = ("user", "is_default", "is_active")
    ordering_fields = ("joined_at",)
    scope_field = "user__profile__org_unit_id"  # like /users/: a unit-scoped viewer sees the members of their units
    required_permission = {
        "list": "users.user.view", "retrieve": "users.user.view", "create": "users.user.edit",
        "partial_update": "users.user.edit", "destroy": "users.user.edit", "reactivate": "users.user.edit",
    }  # fmt: skip

    def scoped_queryset(self, organization: Organization) -> Any:
        return selectors.memberships(organization)

    def get_serializer_class(self) -> Any:
        return s.MembershipUpdateSerializer if self.action in ("partial_update", "update") else s.MembershipSerializer

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.MembershipSerializer, request)
        membership = services.add_membership(_actor(request), self.organization(), data["user"], data.get("is_default"))
        return Response(s.MembershipSerializer(membership).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = _validated(s.MembershipUpdateSerializer, request, partial=True)
        membership = self.get_object()
        if data.get("is_default") is True:
            membership = services.set_default_membership(_actor(request), membership)
        elif data.get("is_default") is False:
            raise ValidationFailed(
                "Choose another default membership instead.",
                message_bn="এর বদলে অন্য একটি সদস্যপদকে ডিফল্ট করুন।",
                details=[{"field": "is_default", "code": "invalid", "message": "Set another one as default."}],
            )
        return Response(s.MembershipSerializer(membership).data)

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        membership = services.deactivate_membership(_actor(request), self.get_object())
        return Response(s.MembershipSerializer(membership).data)

    @extend_schema(request=None, responses=s.MembershipSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        membership = services.reactivate_membership(_actor(request), self.get_object())
        return Response(s.MembershipSerializer(membership).data)
