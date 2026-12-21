"""The demo story's entitlement rule (9.7)."""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command

from apps.workflow.models import EntitlementRule
from core.common.seeding import SeedContext, seeders

pytestmark = pytest.mark.django_db


def test_the_demo_entitlement_is_part_of_the_story_only_and_made_once(monkeypatch):
    from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin

    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Test-only-9x!")
    MockKeycloakAdmin.clear()
    call_command("seed_demo", stdout=StringIO())
    assert not EntitlementRule.objects.exists()
    (seeder,) = seeders("entitlements")
    first = seeder.run(SeedContext(profile="demo"))
    second = seeder.run(SeedContext(profile="demo"))
    assert (first.created, second.created, second.existing) == (1, 0, 1)
    rule = EntitlementRule.objects.get()
    assert rule.extra_role is not None
    assert (rule.mode, rule.qty, rule.extra_role.code) == ("EXTRA_APPROVAL", 5, "STORE_INCHARGE")
