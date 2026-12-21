import uuid

from django.apps import AppConfig


class MasterdataConfig(AppConfig):
    name = "apps.masterdata"
    label = "masterdata"
    verbose_name = "Master data"

    def ready(self) -> None:
        """Items and suppliers can carry attachments (an item's data sheet, a supplier's licence). Both are
        organization-wide master data, so an attachment on them needs an organization-wide scope."""
        from core.files import owners
        from core.organizations.models import Organization
        from core.settings_registry import display_units

        from . import selectors

        def item(org: Organization, pk: uuid.UUID) -> owners.OwnerRecord | None:
            found = selectors.items(org).filter(pk=pk).first()
            return owners.OwnerRecord(found, None) if found else None

        def supplier(org: Organization, pk: uuid.UUID) -> owners.OwnerRecord | None:
            found = selectors.suppliers(org).filter(pk=pk).first()
            return owners.OwnerRecord(found, None) if found else None

        display_units.register(selectors.ft_in_unit_codes)
        owners.register("masterdata.item", item, view_permission="masterdata.item.view")
        owners.register("masterdata.supplier", supplier, view_permission="masterdata.supplier.view")
