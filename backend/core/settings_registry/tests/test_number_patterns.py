"""CR-106: month and day tokens, reset policies, per-warehouse counters, Bangla digits and parallel allocation."""

from __future__ import annotations

import threading
from datetime import date

import pytest
from django.apps import apps
from django.db import connection, transaction

from core.accounts.models import User
from core.common.exceptions import ConflictError, UnprocessableError, ValidationFailed
from core.organizations.tests.factories import make_org
from core.settings_registry import selectors, services
from core.settings_registry.models import NumberDigits, NumberReset, NumberSeries

DAY = date(2026, 12, 20)


def take(organization, day=DAY, warehouse=None, doc_type="requisition"):
    with transaction.atomic():
        return services.next_number(
            organization, doc_type, day, default_prefix="REQ", warehouse_id=warehouse.pk if warehouse else None
        )


def super_admin() -> User:
    return User.objects.create(username="root", is_super_admin=True)


@pytest.fixture
def admin():
    return super_admin()


def series(admin, organization, pattern, reset=NumberReset.FISCAL_YEAR, **extra):
    data = {"doc_type": "requisition", "prefix": "REQ", "pattern": pattern, "reset": reset, **extra}
    return services.create_series(admin, organization, data)


def warehouse(organization, code):
    return apps.get_model("warehouses", "Warehouse").objects.create(organization=organization, code=code, name_en=code)


@pytest.mark.django_db
def test_date_tokens_and_hashes(admin):
    organization = make_org()
    series(admin, organization, "REQ/{YYYY}/{MM}/{DD}/{####}", NumberReset.NEVER)
    assert take(organization) == "REQ/2026/12/20/0001"
    assert take(organization, date(2027, 1, 5)) == "REQ/2027/01/05/0002"


@pytest.mark.django_db
def test_with_a_month_the_year_is_the_calendar_year(admin):
    organization = make_org()
    series(admin, organization, "{YY}{MM}-{###}")
    assert take(organization, date(2027, 2, 1)) == "2702-001"  # fiscal year 2026-27


@pytest.mark.django_db
def test_a_monthly_series_restarts_each_month(admin):
    organization = make_org()
    series(admin, organization, "{YYYY}{MM}-{###}", NumberReset.MONTH)
    assert [take(organization), take(organization)] == ["202612-001", "202612-002"]
    assert take(organization, date(2027, 1, 1)) == "202701-001"
    assert take(organization) == "202612-003"


@pytest.mark.django_db
def test_a_series_that_never_restarts_crosses_fiscal_years(admin):
    organization = make_org()
    series(admin, organization, "F-{###}", NumberReset.NEVER)
    assert take(organization, date(2026, 6, 30)) == "F-001"
    assert take(organization, date(2028, 7, 1)) == "F-002"


@pytest.mark.django_db
def test_each_warehouse_counts_on_its_own(admin):
    organization = make_org()
    a, b = warehouse(organization, "WH-A"), warehouse(organization, "WH-B")
    series(admin, organization, "{WH}/{YYYY}/{###}")
    assert take(organization, warehouse=a) == "WH-A/2026/001"
    assert take(organization, warehouse=b) == "WH-B/2026/001"
    assert take(organization, warehouse=a) == "WH-A/2026/002"
    with pytest.raises(UnprocessableError):
        take(organization)


@pytest.mark.django_db
def test_changing_the_reset_or_the_warehouse_choice_never_repeats_a_number(admin):
    organization = make_org()
    a, b = warehouse(organization, "A"), warehouse(organization, "B")
    row = series(admin, organization, "{YYYY}-{MM}-{###}")
    today = date.today()
    first = [take(organization, today), take(organization, today)]
    services.update_series(admin, row, {"reset": NumberReset.MONTH})
    second = take(organization, today)
    services.update_series(admin, row, {"pattern": "{WH}-{YYYY}-{MM}-{###}"})
    third = [take(organization, today, a), take(organization, today, b)]
    services.update_series(admin, row, {"pattern": "{YYYY}-{MM}-{###}"})
    fourth = take(organization, today)
    ends = [int(x[-3:]) for x in [*first, second, third[0]]]
    assert ends == [1, 2, 3, 4]
    assert third[1].endswith("004")
    assert int(fourth[-3:]) == 5


@pytest.mark.django_db
def test_one_series_per_document_type_and_config_on_every_row(admin):
    organization = make_org()
    row = series(admin, organization, "{YYYY}{MM}-{###}", NumberReset.MONTH)
    take(organization)
    take(organization, date(2027, 1, 1))
    services.update_series(admin, row, {"digits": NumberDigits.BANGLA})
    assert set(NumberSeries.objects.values_list("digits", flat=True)) == {"bangla"}
    with pytest.raises(ConflictError):
        series(admin, organization, "{YYYY}-{###}")


@pytest.mark.parametrize(
    ("pattern", "reset"),
    [
        ("{YYYY}-{DD}-{###}", NumberReset.FISCAL_YEAR),
        ("{YYYY}-{###}", NumberReset.MONTH),
        ("{MM}-{###}", NumberReset.MONTH),
        ("{###}", NumberReset.FISCAL_YEAR),
        ("{YYYY}-{###}-{SEQ:2}", NumberReset.FISCAL_YEAR),
        ("A" * 40 + "{###}", NumberReset.NEVER),
    ],
)
def test_patterns_that_would_repeat_or_overflow_are_refused(pattern, reset):
    with pytest.raises(ValidationFailed):
        services.check_pattern(pattern, reset)


@pytest.mark.django_db
def test_a_government_file_number_is_stored_latin_and_shown_in_bangla(admin):
    organization = make_org()
    series(admin, organization, "৫৪.০১.০০০০.২০৭.৫৩.{###}.{YY}", digits=NumberDigits.BANGLA)
    number = take(organization)
    assert number == "54.01.0000.207.53.001.26"
    shown = selectors.number_display(organization)
    assert shown(number) == "৫৪.০১.০০০০.২০৭.৫৩.০০১.২৬"
    assert shown("REQ-2026-000001") == "REQ-2026-000001"


@pytest.mark.django_db
def test_latin_series_are_shown_as_stored(admin):
    organization = make_org()
    series(admin, organization, "{PREFIX}-{YYYY}-{###}")
    assert selectors.bangla_number_shapes(organization) == []


@pytest.mark.django_db
def test_object_ids_stay_latin(admin):
    organization = make_org()
    data = {"doc_type": "inventory.unit", "prefix": "INV", "pattern": "{YYYY}-{###}", "digits": "bangla"}
    with pytest.raises(ValidationFailed):
        services.create_series(admin, organization, data)
    with pytest.raises(ValidationFailed):
        services.create_series(admin, organization, {**data, "digits": "latin", "pattern": "ক-{YYYY}-{###}"})


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("per_warehouse", [False, True])
def test_100_parallel_allocations_give_no_duplicates(per_warehouse):
    organization = make_org()
    stores = [warehouse(organization, "A"), warehouse(organization, "B")]
    if per_warehouse:
        series(super_admin(), organization, "{WH}-{YYYY}-{###}")
    taken: list[str] = []
    failures: list[BaseException] = []
    gate = threading.Semaphore(20)  # 20 connections at a time: the server allows 100

    def work(index: int) -> None:
        with gate:
            try:
                taken.append(take(organization, warehouse=stores[index % 2] if per_warehouse else None))
            except BaseException as exc:
                failures.append(exc)
            finally:
                connection.close()

    threads = [threading.Thread(target=work, args=(i,)) for i in range(100)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert not failures
    assert len(taken) == len(set(taken)) == 100
