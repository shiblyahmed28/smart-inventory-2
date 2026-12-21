"""Number allocation: format, fiscal-year reset, rollback, and no gaps or duplicates under concurrency."""

from __future__ import annotations

import threading
from datetime import date

import pytest
from django.db import connection, transaction

from core.common.exceptions import ValidationFailed
from core.organizations.tests.factories import make_org
from core.settings_registry import services
from core.settings_registry.models import NumberSeries

JULY_2026 = date(2026, 7, 1)
JUNE_2027 = date(2027, 6, 30)
JULY_2027 = date(2027, 7, 1)


def take(organization, day=JULY_2026, doc_type="requisition", prefix="REQ"):
    with transaction.atomic():
        return services.next_number(organization, doc_type, day, default_prefix=prefix)


@pytest.mark.django_db
def test_numbers_count_up_in_the_default_pattern():
    organization = make_org()
    assert [take(organization) for _ in range(3)] == ["REQ-2026-000001", "REQ-2026-000002", "REQ-2026-000003"]


@pytest.mark.django_db
def test_the_counter_resets_with_the_fiscal_year_not_the_calendar_year():
    organization = make_org()
    assert take(organization, JULY_2026) == "REQ-2026-000001"
    assert take(organization, date(2027, 1, 15)) == "REQ-2026-000002"
    assert take(organization, JUNE_2027) == "REQ-2026-000003"
    assert take(organization, JULY_2027) == "REQ-2027-000001"


@pytest.mark.django_db
def test_a_new_fiscal_year_keeps_the_prefix_and_pattern():
    organization = make_org()
    take(organization)
    NumberSeries.objects.update(prefix="PR", pattern="{PREFIX}/{FY}/{SEQ:4}")
    assert take(organization, JULY_2027) == "PR/2027-28/0001"


@pytest.mark.django_db
def test_document_types_and_organizations_count_separately():
    a, b = make_org(), make_org("ORG-B")
    take(a)
    assert take(a, doc_type="grn", prefix="GRN") == "GRN-2026-000001"
    assert take(b) == "REQ-2026-000001"


@pytest.mark.django_db
def test_a_type_without_a_prefix_uses_its_name():
    with transaction.atomic():
        assert services.next_number(make_org(), "inventory.grn", JULY_2026) == "GRN-2026-000001"


@pytest.mark.django_db
def test_a_rolled_back_document_gives_its_number_back():
    organization = make_org()
    take(organization)
    with pytest.raises(RuntimeError, match="posting failed"), transaction.atomic():
        assert services.next_number(organization, "requisition", JULY_2026) == "REQ-2026-000002"
        raise RuntimeError("posting failed")
    assert take(organization) == "REQ-2026-000002"


@pytest.mark.django_db
def test_an_invalid_document_type_is_a_programming_error():
    with pytest.raises(ValueError, match="Invalid document type"), transaction.atomic():
        services.next_number(make_org(), "Not A Type", JULY_2026)


@pytest.mark.django_db(transaction=True)
def test_it_refuses_to_run_outside_a_transaction():
    with pytest.raises(RuntimeError, match=r"inside transaction\.atomic"):
        services.next_number(make_org(), "requisition", JULY_2026)


@pytest.mark.parametrize("pattern", ["{PREFIX}-{FY}-{SEQ:6}", "{YYYY}/{SEQ:4}", "INV-{YYYY}-{SEQ:12}"])
def test_valid_patterns(pattern):
    services.check_pattern(pattern)


@pytest.mark.parametrize(
    "pattern",
    [
        "{PREFIX}-{YYYY}",
        "{SEQ:6}",
        "{YYYY}-{SEQ:6}-{SEQ:2}",
        "{YYYY}-{SEQ:0}",
        "{YYYY}-{DAY}-{SEQ:6}",
        "{YYYY} {SEQ:6}",
    ],
)
def test_invalid_patterns(pattern):
    with pytest.raises(ValidationFailed):
        services.check_pattern(pattern)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("series_exists", [True, False], ids=["existing-series", "first-ever-allocation"])
def test_gap_free_under_20_concurrent_allocations(series_exists):
    """20 threads, each with its own connection and transaction, some of which roll back after taking a number."""
    organization = make_org()
    with transaction.atomic():
        services._fiscal_year(organization, JULY_2026)
    already = 0
    if series_exists:
        take(organization)
        already = 1

    workers, rolled_back = 20, 5
    barrier = threading.Barrier(workers + rolled_back)
    committed: list[str] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    class Abort(Exception):
        pass

    def work(fail: bool) -> None:
        try:
            barrier.wait(timeout=30)
            with transaction.atomic():
                number = services.next_number(organization, "requisition", JULY_2026, default_prefix="REQ")
                if fail:
                    raise Abort
            with lock:
                committed.append(number)
        except Abort:
            pass
        except BaseException as exc:  # reported in the main thread
            with lock:
                errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=work, args=(i < rolled_back,)) for i in range(workers + rolled_back)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert not errors, errors
    assert sorted(committed) == [f"REQ-2026-{n:06d}" for n in range(already + 1, already + workers + 1)]
    assert NumberSeries.objects.get(organization=organization).next_value == already + workers + 1
