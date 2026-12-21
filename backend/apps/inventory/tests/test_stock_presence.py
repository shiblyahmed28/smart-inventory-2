"""A warehouse or location that still holds stock cannot be deactivated (the TBD `FUTURE(5.1)` of 4.1)."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.inventory.models import InventoryBalance
from apps.inventory.presence import DatabaseStockPresence
from apps.inventory.services import posting
from apps.warehouses import services as wh
from apps.warehouses.models import OperationalStatus
from core.common.exceptions import ConflictError
from core.settings_registry import services as settings_services

pytestmark = pytest.mark.django_db


@pytest.fixture
def stocked(posted):
    return InventoryBalance.objects.get()


def issue(actor, balance: InventoryBalance, qty: str) -> None:
    """Take stock out the way everything does: through the posting service."""
    line = posting.PostingLine(
        item_id=balance.item_id,
        qty=Decimal(qty),
        uom_id=balance.item.base_uom_id,
        from_location_id=balance.location_id,
        from_status_id=balance.status_id,
    )
    request = posting.PostingRequest(
        organization=balance.organization,
        txn_type="ADJUSTMENT",
        warehouse_id=balance.warehouse_id,
        lines=(line,),
        reason_code="COUNT_CORRECTION",
    )
    posting.post_transaction(request, actor, str(uuid.uuid4()))


def test_a_warehouse_with_stock_cannot_be_deactivated(actor, warehouse, stocked):
    with pytest.raises(ConflictError) as raised:
        wh.set_warehouse_status(actor, warehouse, OperationalStatus.INACTIVE)
    assert raised.value.code == "has_stock" and raised.value.message_bn
    warehouse.refresh_from_db()
    assert warehouse.status == OperationalStatus.ACTIVE and warehouse.is_active


def test_it_can_once_the_stock_is_gone(actor, warehouse, stocked):
    issue(actor, stocked, "5")
    assert wh.set_warehouse_status(actor, warehouse, OperationalStatus.INACTIVE).status == "INACTIVE"


def test_other_statuses_are_not_blocked_by_stock(actor, warehouse, stocked):
    assert wh.set_warehouse_status(actor, warehouse, OperationalStatus.MAINTENANCE).status == "MAINTENANCE"
    assert wh.set_warehouse_status(actor, warehouse, OperationalStatus.BLOCKED).status == "BLOCKED"


def test_negative_stock_also_counts_as_holding_stock(actor, warehouse, stocked):
    org = stocked.organization
    settings_services.set_value(
        actor, "inventory.allow_negative_stock", True, organization=org, warehouse_id=warehouse.pk
    )
    issue(actor, stocked, "7")
    with pytest.raises(ConflictError, match="holds stock"):
        wh.set_warehouse_status(actor, warehouse, OperationalStatus.INACTIVE)


def test_stock_in_another_warehouse_does_not_block(actor, make_warehouse, stocked):
    other = make_warehouse("WH-B")
    assert wh.set_warehouse_status(actor, other, OperationalStatus.INACTIVE).status == "INACTIVE"


def test_a_location_with_stock_cannot_be_deactivated(actor, location, stocked):
    with pytest.raises(ConflictError) as raised:
        wh.set_location_status(actor, location, OperationalStatus.INACTIVE)
    assert raised.value.code == "has_stock"
    issue(actor, stocked, "5")
    assert wh.set_location_status(actor, location, OperationalStatus.INACTIVE).status == "INACTIVE"


def test_the_api_answers_409_has_stock_and_nothing_changes(two_orgs, actor, warehouse, location, stocked):
    client = two_orgs.a.client
    res = client.delete(reverse("warehouse-detail", kwargs={"pk": warehouse.pk}))
    assert res.status_code == 409 and res.json()["error"]["code"] == "has_stock"
    res = client.patch(reverse("warehouse-detail", kwargs={"pk": warehouse.pk}), {"status": "INACTIVE"}, format="json")
    assert res.status_code == 409
    res = client.delete(reverse("location-detail", kwargs={"pk": location.pk}))
    assert res.status_code == 409 and res.json()["error"]["code"] == "has_stock"
    issue(actor, stocked, "5")
    assert client.delete(reverse("location-detail", kwargs={"pk": location.pk})).status_code == 200
    assert client.delete(reverse("warehouse-detail", kwargs={"pk": warehouse.pk})).status_code == 200


def test_another_organizations_stock_never_blocks(two_orgs, stocked):
    other_org = two_orgs.b.organization
    other = wh.create_warehouse(two_orgs.b.user, other_org, {"code": "WH-A", "name_en": "Theirs"})
    presence = DatabaseStockPresence()
    assert presence.warehouse_holds_stock(stocked.organization_id, stocked.warehouse_id) is True
    assert presence.warehouse_holds_stock(other_org.pk, stocked.warehouse_id) is False  # wrong organization: nothing
    assert presence.warehouse_holds_stock(other_org.pk, other.pk) is False
