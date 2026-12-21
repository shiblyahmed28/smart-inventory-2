"""Rolling back the transfer approval history (0015) removes only the rows 0015 wrote."""

from __future__ import annotations

import importlib
import uuid

import pytest
from django.apps import apps

from apps.warehouses import services as wh
from apps.workflow.api.serializers import step_people
from apps.workflow.models import ApprovalAction, ApprovalInstance


@pytest.mark.django_db
def test_rolling_back_keeps_the_approvals_the_engine_gave(two_orgs):
    history = importlib.import_module("apps.inventory.migrations.0015_transfer_approval_history")
    guard = importlib.import_module("apps.inventory.migrations.0016_keep_engine_approvals_on_rollback")
    org = two_orgs.a.organization
    store = wh.create_warehouse(two_orgs.a.user, org, {"code": "WH-A", "name_en": "Depot"})

    def row() -> ApprovalInstance:
        return ApprovalInstance.objects.create(
            organization=org, document_type="transfer", document_id=uuid.uuid4(), document_number="T",
            document_version=1, warehouse_id=store.pk, status="APPROVED",
        )  # fmt: skip

    written, given = row(), row()
    ApprovalAction.objects.create(
        organization=org, instance=written, step=0, action="APPROVE", comment=guard.WRITTEN_BY_0015,
        actor=two_orgs.a.user,
    )  # fmt: skip
    guard.keep_the_engines(apps, None)
    history.forget(apps, None)
    assert list(ApprovalInstance.objects.values_list("pk", flat=True)) == [given.pk]
    guard.unmark(apps, None)  # migrated forward again: the row is what it was
    given.refresh_from_db()
    assert given.steps == [] and step_people(given.steps) == []
