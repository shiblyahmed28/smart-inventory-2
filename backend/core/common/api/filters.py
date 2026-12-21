"""Whitelisted filtering: `?field=`, `?field__in=a,b` for fields a view lists in `filter_fields`.

Anything not listed is ignored (never turned into an ORM lookup), so clients cannot probe arbitrary columns.
"""

from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import BooleanField, QuerySet
from rest_framework.filters import BaseFilterBackend
from rest_framework.request import Request

from core.common.exceptions import ValidationFailed


class WhitelistFilterBackend(BaseFilterBackend):
    def filter_queryset(self, request: Request, queryset: QuerySet[Any], view: Any) -> QuerySet[Any]:
        allowed: tuple[str, ...] = tuple(getattr(view, "filter_fields", ()))
        filters: dict[str, Any] = {}
        for param in request.query_params:
            raw = request.query_params.get(param, "")
            field, _, lookup = param.partition("__")
            if field not in allowed or lookup not in ("", "in"):
                continue
            model_field = queryset.model._meta.get_field(field)
            if isinstance(model_field, BooleanField):  # `true`/`false`/`1`/`0`, any case
                raw = {"true": "True", "1": "True", "false": "False", "0": "False"}.get(raw.lower(), raw)
            try:
                if lookup == "in":
                    filters[param] = [model_field.to_python(part) for part in raw.split(",") if part != ""]
                else:
                    filters[field] = model_field.to_python(raw)
            except DjangoValidationError:
                raise ValidationFailed(
                    f"'{raw}' is not a valid value for {field}.",
                    message_bn=f"'{raw}' {field}-এর জন্য বৈধ মান নয়।",
                    details=[{"field": param, "code": "invalid", "message": "Invalid value."}],
                ) from None
        return queryset.filter(**filters) if filters else queryset

    def get_schema_operation_parameters(self, view: Any) -> list[dict[str, Any]]:
        return [
            {"name": name, "in": "query", "required": False, "schema": {"type": "string"}}
            for name in getattr(view, "filter_fields", ())
        ]
