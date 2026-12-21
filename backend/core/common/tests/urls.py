"""URLConf for the API-behaviour tests (error envelope, idempotency, pagination, filters)."""

from django.urls import path
from rest_framework import serializers
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.common.api.exceptions import json_404, json_500
from core.common.api.fields import MoneyField, QuantityField
from core.common.api.pagination import CursorPagination
from core.common.exceptions import (
    ConflictError,
    InvalidState,
    NotFoundError,
    PreconditionFailed,
    UnprocessableError,
)
from core.common.idempotency import idempotent
from core.common.tests.testapp.models import Widget

CALLS: list[dict[str, object]] = []


class Open(APIView):
    permission_classes = [AllowAny]


class Boom(Open):
    def get(self, request, kind):
        if kind == "validation":

            class S(serializers.Serializer):
                name = serializers.CharField()
                lines = serializers.ListField(child=serializers.IntegerField())

            S(data={"lines": ["x"]}).is_valid(raise_exception=True)
        if kind == "not-found":
            raise NotFoundError()
        if kind == "conflict":
            raise ConflictError()
        if kind == "invalid-state":
            raise InvalidState()
        if kind == "stock":
            raise UnprocessableError(
                "Only 4.000000 PCS available.", message_bn="মাত্র ৪ পিস আছে।", code="insufficient_stock"
            )
        if kind == "precondition":
            raise PreconditionFailed()
        raise RuntimeError("secret internal detail")


class Denied(APIView):
    """Uses the project default permission (deny-all)."""

    def get(self, request):
        return Response({"never": "reached"})


class Create(Open):
    @idempotent
    def post(self, request):
        CALLS.append(dict(request.data))
        if request.data.get("fail"):
            raise UnprocessableError("nope", code="item_locked")
        return Response({"id": len(CALLS), "echo": request.data}, status=201)


class Numbers(Open):
    def get(self, request):
        class S(serializers.Serializer):
            qty = QuantityField()
            cost = MoneyField()

        from decimal import Decimal

        return Response(S({"qty": Decimal("12.5"), "cost": Decimal("3")}).data)


class WidgetSerializer(serializers.ModelSerializer):
    class Meta:
        model = Widget
        fields = ["id", "name", "organization_id", "created_at"]


class WidgetList(ListAPIView):
    permission_classes = [AllowAny]
    queryset = Widget.objects.order_by("id")
    serializer_class = WidgetSerializer
    filter_fields = ("name", "organization_id", "is_active")
    search_fields = ("name",)
    ordering_fields = ("name", "created_at")


class WidgetCursor(WidgetList):
    pagination_class = CursorPagination


urlpatterns = [
    path("boom/<str:kind>/", Boom.as_view()),
    path("denied/", Denied.as_view()),
    path("create/", Create.as_view()),
    path("create-other/", Create.as_view()),
    path("numbers/", Numbers.as_view()),
    path("widgets/", WidgetList.as_view()),
    path("widgets-cursor/", WidgetCursor.as_view()),
]
handler404 = json_404
handler500 = json_500
