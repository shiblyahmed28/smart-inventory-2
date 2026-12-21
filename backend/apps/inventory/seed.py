"""Statuses and adjustment reasons of every active organization (5.1). Idempotent: `ensure_defaults` finds rows by
code and never overwrites them.

`seed_demo --only opening_stock` (after a full `seed_demo`) posts opening stock into the demo's central store, through
the posting service (invariant 7). It is not part of the default run: posted stock cannot be removed, so a database
with it can no longer be `--reset`."""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction

from apps.masterdata import selectors as masterdata
from apps.masterdata.models import Tracking
from apps.warehouses import selectors as warehouses
from core.common.seeding import SeedContext, SeedResult, seeder
from core.organizations import selectors as organizations

from . import seed_story, selectors
from .models import AdjustmentReason, InventoryStatus, TransactionType
from .services import defaults
from .services.posting import PostingLine, PostingRequest, post_transaction

DEMO_ORGANIZATION, DEMO_WAREHOUSE, DEMO_ITEMS = "SPECTRUM-DEMO", "WH-A", 12


def _reset(ctx: SeedContext) -> int:
    removed = 0
    for organization in organizations.active_organizations():
        # Refused by the database once anything is posted (the ledger names the statuses): start a new one then.
        removed += AdjustmentReason.objects.for_org(organization).delete()[0]
        removed += InventoryStatus.objects.for_org(organization).delete()[0]
    return removed


@seeder("inventory", order=39, reset=_reset)
def seed_inventory(ctx: SeedContext) -> SeedResult:
    created = existing = 0
    for organization in organizations.active_organizations():
        new = defaults.ensure_defaults(organization)
        created += new
        existing += len(defaults.SYSTEM_STATUSES) + len(defaults.SYSTEM_REASONS) - new
    return SeedResult(created=created, existing=existing)


@seeder("opening_stock", order=45, on_request=True)
def seed_opening_stock(ctx: SeedContext) -> SeedResult:
    organization = next((o for o in organizations.active_organizations() if o.code == DEMO_ORGANIZATION), None)
    if organization is None:
        return SeedResult()
    warehouse = warehouses.warehouses_in_scope(organization, None).filter(code=DEMO_WAREHOUSE).first()
    if warehouse is None:
        return SeedResult()
    items = list(
        masterdata.items(organization).filter(is_active=True, tracking_mode=Tracking.BULK).order_by("code")[:DEMO_ITEMS]
    )
    places = list(
        warehouses.locations(organization)
        .filter(warehouse=warehouse, is_receivable=True, system_type="", full_code__startswith="A-01-")
        .order_by("full_code")
    )
    if not items or not places or selectors.opened_items(organization, warehouse.pk, [x.pk for x in items]):
        return SeedResult(existing=len(items))
    available = selectors.statuses(organization).get(code="AVAILABLE")
    lines = tuple(
        PostingLine(
            item_id=item.pk,
            qty=Decimal(20 + 5 * number),
            uom_id=item.base_uom_id,
            to_location_id=places[number % len(places)].pk,
            to_status_id=available.pk,
            unit_cost=item.standard_cost if item.standard_cost is not None else Decimal(100),
        )
        for number, item in enumerate(items)
    )
    request = PostingRequest(organization, TransactionType.OPENING, warehouse.pk, lines, remarks="Demo opening stock")
    post_transaction(request, None, f"seed-opening-{warehouse.pk.hex}")
    return SeedResult(created=len(lines))


@seeder("history", order=50, story=True)
def seed_history(ctx: SeedContext) -> SeedResult:
    """Three months of movements (seed_story). Only into an organization with an empty ledger."""
    organization = next((o for o in organizations.active_organizations() if o.code == DEMO_ORGANIZATION), None)
    if organization is None or seed_story.already_told(organization):
        return SeedResult()
    with transaction.atomic():
        return seed_story.tell(organization)
