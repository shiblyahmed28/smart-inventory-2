"""Organization isolation of the phase 7 endpoints that have a detail URL (AGENTS.md invariant 11)."""

from __future__ import annotations

import itertools
import uuid

import pytest

from apps.identification.models import LabelTemplate
from apps.identification.services import sessions, templates
from apps.warehouses import services as wh
from tests.isolation.harness import assert_isolated

pytestmark = pytest.mark.django_db


def actor_of(two_orgs, organization):
    return two_orgs.a.user if organization.pk == two_orgs.a.organization.pk else two_orgs.b.user


def test_label_templates_are_isolated(two_orgs):
    def make(organization) -> LabelTemplate:
        templates.ensure_default_templates(organization)
        return LabelTemplate.objects.for_org(organization).get(code="SMALL")

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda row: f"/api/v1/label-templates/{row.pk}/",
        list_url="/api/v1/label-templates/",
    )


@pytest.mark.parametrize("direction", ["IN", "OUT"])
def test_scan_sessions_are_isolated(two_orgs, direction):
    codes = itertools.count(1)
    base = f"/api/v1/mass-stock-{direction.lower()}/"

    def make(organization):
        actor = actor_of(two_orgs, organization)
        warehouse = wh.create_warehouse(actor, organization, {"code": f"W{next(codes)}", "name_en": "W"})
        return sessions.start(actor, organization, direction, warehouse.pk, {})

    assert_isolated(
        two_orgs,
        make_object=make,
        detail_url=lambda row: f"{base}{row.pk}/",
        list_url=base,
        write_headers=lambda: {"Idempotency-Key": str(uuid.uuid4())},
    )
    theirs = make(two_orgs.b.organization)
    url = f"{base}{theirs.pk}/"
    for rest, body in (("scans/", {"value": "x"}), ("post/", {})):
        response = two_orgs.a.client.post(
            url + rest, body, format="json", headers={"Idempotency-Key": "0b0e0c1e-0000-4000-8000-000000000001"}
        )
        assert response.status_code == 404, rest
    assert (
        two_orgs.a.client.delete(
            f"{url}lines/{theirs.pk}/", headers={"Idempotency-Key": "0b0e0c1e-0000-4000-8000-000000000002"}
        ).status_code
        == 404
    )
