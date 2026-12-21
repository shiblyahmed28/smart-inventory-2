"""Monthly snapshots and the header search over HTTP (8.6). Thin."""

from __future__ import annotations

import uuid
from typing import Any

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response

from core.audit import services as audit
from core.common.exceptions import NotFoundError
from core.organizations.api.views import OrgScopedViewSet
from core.rbac.api.permissions import ANY_MEMBER

from .. import search
from ..services import statements
from . import serializers as s
from .report_views import _actor, _number

PAGE_SIZE, MAX_PAGE_SIZE = 50, 200


def _money(value: Any) -> str:
    return f"{value:.2f}"


def _quantity(value: Any) -> str:
    return statements.render.plain(value, statements.QUANTITY)


class SnapshotViewSet(OrgScopedViewSet):
    required_permission = {
        "list": statements.SNAPSHOT_VIEW,
        "lines": statements.SNAPSHOT_VIEW,
        "statement": statements.SNAPSHOT_VIEW,
    }

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        at, found = statements.listing(_actor(request), self.organization())
        shown = [
            {
                "id": str(snapshot.pk),
                "period_start": snapshot.period_start.isoformat(),
                "period_end": snapshot.period_end.isoformat(),
                "taken_at": snapshot.taken_at.isoformat(),
                **({} if closing is None else {"closing_value": _money(closing)}),
            }
            for snapshot, closing in found
        ]
        return Response({"results": shown, "money": at.money})

    @extend_schema(
        parameters=[
            OpenApiParameter("warehouse", OpenApiTypes.UUID),
            OpenApiParameter("page", int),
            OpenApiParameter("page_size", int),
        ],
        responses=OpenApiTypes.OBJECT,
    )
    def lines(self, request: Request, pk: uuid.UUID) -> Response:
        snapshot, at = statements.visible(_actor(request), self.organization(), pk)
        checked = s.SnapshotLinesQuerySerializer(data=request.query_params)
        checked.is_valid(raise_exception=True)
        ids = at.warehouse_ids
        if warehouse := checked.validated_data.get("warehouse"):
            if warehouse not in ids:
                raise NotFoundError()
            ids = (warehouse,)
        page = _number(request, "page", 1, 1_000_000)
        size = _number(request, "page_size", PAGE_SIZE, MAX_PAGE_SIZE)
        rows = statements.lines(snapshot, ids)
        results = []
        for row in rows[(page - 1) * size : page * size]:
            found = statements.figures(row, at.money)
            shown = {
                "warehouse_code": found["warehouse_code"],
                "sku": found["sku"],
                "item_name_en": found["item_name_en"],
                "item_name_bn": found["item_name_bn"],
                "unit_code": found["unit_code"],
                **{name: _quantity(found[name]) for name in statements.QUANTITIES},
            }
            if at.money:
                shown |= {name: _money(found[name]) for name in statements.VALUES}
            results.append(shown)
        return Response({"count": rows.count(), "page": page, "page_size": size, "results": results})

    @extend_schema(
        parameters=[OpenApiParameter("file", str, enum=["pdf", "xlsx"]), OpenApiParameter("language", str)],
        responses={200: OpenApiTypes.BINARY},
    )
    def statement(self, request: Request, pk: uuid.UUID) -> HttpResponse:
        organization = self.organization()
        snapshot, at = statements.visible(_actor(request), organization, pk)
        checked = s.SnapshotStatementQuerySerializer(data=request.query_params)
        checked.is_valid(raise_exception=True)
        fmt, language = checked.validated_data["file"], checked.validated_data["language"]
        content = statements.content(snapshot, at, fmt, language)
        audit.record(
            _actor(request),
            "analytics.snapshot.downloaded",
            snapshot,
            audit.diff({}, {"format": fmt, "warehouses": len(at.warehouse_ids)}),
        )
        response = HttpResponse(content, content_type=statements.CONTENT_TYPES[fmt])
        response["Content-Disposition"] = f'attachment; filename="{statements.file_name(snapshot, fmt)}"'
        response["Cache-Control"] = "private, no-store"
        return response


class SearchViewSet(OrgScopedViewSet):
    # each kind of result has its own permission; someone with none of them gets 403
    required_permission = {"list": ANY_MEMBER}

    @extend_schema(parameters=[OpenApiParameter("q", str, required=True)], responses=OpenApiTypes.OBJECT)
    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        search.ensure_may(_actor(request), self.organization())
        checked = s.SearchQuerySerializer(data=request.query_params)
        checked.is_valid(raise_exception=True)
        groups = search.search(_actor(request), self.organization(), checked.validated_data["q"])
        return Response({"groups": groups})
