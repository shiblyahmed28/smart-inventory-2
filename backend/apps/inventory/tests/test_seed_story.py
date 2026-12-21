from datetime import timedelta
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.db.models import Sum
from django.utils import timezone

from apps.inventory import seed_story, selectors
from apps.inventory.models import InventoryBalance, InventoryTransaction, StockTransfer
from apps.masterdata import seed as masterdata_seed
from apps.masterdata.models import Item
from core.common.seeding import as_of
from core.organizations.models import Organization

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Test-only-9x!")


def _on_hand(item_name: str, warehouse: str) -> Decimal:
    rows = InventoryBalance.objects.filter(
        organization__code="SPECTRUM-DEMO", item__name_en=item_name, warehouse__code=warehouse
    )
    return rows.aggregate(n=Sum("on_hand"))["n"] or Decimal(0)


def test_the_demo_profile_tells_the_story_once(monkeypatch, django_capture_on_commit_callbacks):
    # a short story: the full three months take minutes and are run on the prod-like stack
    monkeypatch.setattr(seed_story, "DAYS", 36)
    monkeypatch.setattr(masterdata_seed, "CATALOGUE_SIZE", 260)
    out = StringIO()
    with django_capture_on_commit_callbacks(execute=True):
        call_command("seed_demo", "--profile", "demo", stdout=out)

    assert Item.objects.filter(organization__code="SPECTRUM-DEMO").count() == 260
    for name, expected in seed_story.FIXED.items():
        assert [_on_hand(name, code) for code in ("WH-A", "WH-B", "WH-C")] == list(map(Decimal, expected))
    posted = InventoryTransaction.objects.filter(organization__code="SPECTRUM-DEMO")
    first = posted.earliest("posted_at").posted_at
    assert first is not None and first < timezone.now() - timedelta(days=30)
    assert set(posted.values_list("txn_type", flat=True)) >= {
        "OPENING", "RECEIPT", "ISSUE", "RETURN", "ADJUSTMENT", "TRANSFER_DISPATCH", "TRANSFER_RECEIVE"
    }  # fmt: skip
    assert StockTransfer.objects.filter(organization__code="SPECTRUM-DEMO").exists()
    call_command("ledger_verify", stdout=StringIO())
    assert selectors.reorder_events(Organization.objects.get(code="SPECTRUM-DEMO"), None, {}).exists()

    count = posted.count()
    call_command("seed_demo", "--profile", "demo", stdout=StringIO())
    assert posted.count() == count


def test_plain_seed_demo_leaves_the_story_out():
    call_command("seed_demo", stdout=StringIO())
    assert not InventoryTransaction.objects.exists()


def test_as_of_puts_the_clock_back(monkeypatch):
    real = timezone.now
    then = real() - timedelta(days=5)
    with pytest.raises(RuntimeError), as_of(then):
        assert timezone.now() == then
        raise RuntimeError
    assert timezone.now is real
