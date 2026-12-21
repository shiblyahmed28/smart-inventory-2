from io import StringIO

import pytest
from django.core.management import call_command

from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin
from core.organizations.models import FiscalYear, Organization, OrgUnit

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _env(settings, monkeypatch):
    settings.ADAPTERS = {**settings.ADAPTERS, "keycloak_admin": "mock"}
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Test-only-9x!")
    MockKeycloakAdmin.clear()


def seed(*args):
    out = StringIO()
    call_command("seed_demo", *args, stdout=out)
    return out.getvalue()


def test_demo_organizations_and_units_exist_once():
    seed()
    seed()  # idempotent
    assert set(Organization.objects.values_list("code", flat=True)) == {"SPECTRUM-DEMO", "DEMO-2"}
    spectrum = Organization.objects.get(code="SPECTRUM-DEMO")
    units = {u.code: u for u in OrgUnit.objects.for_org(spectrum)}
    assert set(units) == {"HO", "ACC", "ICT", "CTG"}
    assert units["ACC"].parent == units["HO"] and units["ICT"].parent == units["HO"] and units["CTG"].parent is None
    assert OrgUnit.objects.for_org(Organization.objects.get(code="DEMO-2")).count() == 1
    assert FiscalYear.objects.for_org(spectrum).count() == 1


def test_second_run_creates_nothing():
    seed()
    assert "seed organizations [demo]: created 0, already there 2" in seed()


def test_brand_colours_pass_the_contrast_rule():
    seed()
    assert Organization.objects.get(code="SPECTRUM-DEMO").brand_color == "#1F4E79"
