from django.apps import AppConfig


class InventoryConfig(AppConfig):
    name = "apps.inventory"
    label = "inventory"
    verbose_name = "Inventory"

    def ready(self) -> None:
        from apps.warehouses import location_hooks
        from apps.warehouses.stock_presence import register_stock_presence
        from core.common import events
        from core.files import owners
        from core.organizations import ledger_lock
        from core.settings_registry import registry as settings_registry

        from . import approvals, handlers, selectors
        from .presence import DatabaseStockPresence, has_postings
        from .services import reorder, transfers  # noqa: F401  (transfers registers its reversal hook)
        from .services.identifiers import on_locations_created

        register_stock_presence(DatabaseStockPresence())
        owners.register("inventory.stockdocument", selectors.document_owner, view_permission="inventory.stock.view")
        ledger_lock.register(has_postings)
        location_hooks.register(on_locations_created)
        settings_registry.register_guard(
            "valuation.average_scope", lambda pk: ledger_lock.ensure_no_postings(pk, "valuation.average_scope")
        )
        events.subscribe("organizations.organization.created", handlers.on_organization_created)
        reorder.connect()
        approvals.register()
