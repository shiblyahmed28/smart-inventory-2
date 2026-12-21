import uuid
from typing import Any

from django.apps import AppConfig


def _on_organization_created(*, organization_id: uuid.UUID, **_: Any) -> None:
    from core.organizations import selectors as organizations

    from .services import templates

    organization = organizations.organization_by_id(organization_id)
    if organization is not None:
        templates.ensure_default_templates(organization)


class IdentificationConfig(AppConfig):
    name = "apps.identification"
    label = "identification"
    verbose_name = "Identification"

    def ready(self) -> None:
        from core.common import events

        from . import adapters  # noqa: F401  (registers the printers)
        from .services import policies

        policies.register()
        events.subscribe("organizations.organization.created", _on_organization_created)
