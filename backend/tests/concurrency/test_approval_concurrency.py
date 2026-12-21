"""Two approvers click at the same moment (9.1): one approval, one transition, one reservation."""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.inventory.models import StockReservation
from apps.inventory.services import transfers
from apps.inventory.tests.world import build_world
from apps.warehouses import services as wh
from apps.workflow.models import ApprovalAction, InstanceStatus
from apps.workflow.services import engine
from core.organizations.tests.factories import make_member, make_org
from core.organizations.tests.fixtures import grant
from core.settings_registry import services as settings_services

from .test_posting_concurrency import run_together

pytestmark = pytest.mark.django_db(transaction=True)


def test_two_approvals_at_once_move_it_once(user_factory):
    owner = user_factory(username="owner", is_super_admin=True)
    organization = make_org("ORG-C")
    make_member(owner, organization)
    world = build_world(owner, organization)
    world.receive(20)
    other = wh.create_warehouse(owner, organization, {"code": "WH-B", "name_en": "Depot"})
    settings_services.set_value(owner, "inventory.transfer_approval", True, organization=organization)
    approvers = []
    for name in ("first", "second"):
        user = user_factory(username=name)
        grant(user, organization, ["inventory.transfer.approve"])
        approvers.append(user)
    line = transfers.TransferLine(world.item.pk, Decimal(8), world.a.pk)
    transfer = transfers.create(owner, organization, world.warehouse.pk, other.pk, {}, [line])
    instance = engine.submit(owner, organization, "transfer", transfer.pk)

    def approve(user):
        return lambda: engine.act(user, organization, instance.pk, "APPROVE").status

    results = run_together(approve(approvers[0]), approve(approvers[1]))
    assert sorted(outcome for outcome, _ in results) == ["ok", "refused"], results
    instance.refresh_from_db()
    assert instance.status == InstanceStatus.APPROVED
    assert ApprovalAction.objects.filter(instance=instance).count() == 1
    assert StockReservation.objects.filter(source_doc_id=transfer.pk).count() == 1
