"""Volume (3.5). The import calls the same services as the screens, so its speed is theirs: about 30 ms per item.

By default 1,000 items run in `make check` with a per-row budget. `IMPORT_VOLUME_ROWS=10000` runs the full onboarding
size; the measured figures are in D-048 (the prompt's "under 2 minutes" is not reachable without a second write
path, which AGENTS.md forbids)."""

from __future__ import annotations

import os
import time

import pytest

from apps.imports import services
from apps.masterdata import models as m

from .conftest import item_row

pytestmark = [pytest.mark.django_db, pytest.mark.slow]

ROWS = int(os.environ.get("IMPORT_VOLUME_ROWS", "1000"))
# Measured 30-44 ms an item at 1,000 rows (more on a busy machine), 58 ms at 10,000 (D-048). The budget is a guard
# against a several-fold regression, not a benchmark, so it leaves room for a loaded CI machine.
BUDGET_MS_PER_ROW = 100 if ROWS <= 2000 else 150


def test_a_large_file_is_checked_and_imported_in_linear_time(org, actor, base_data, sheet):
    content = sheet(
        "ITEM", [item_row(name_en=f"Item {i}", name_bn=f"পণ্য {i}", legacy_code=f"L-{i}") for i in range(ROWS)]
    )
    started = time.monotonic()
    job = services.create_job(actor, org, "ITEM", "ALL_OR_NOTHING", "volume.xlsx", content)
    uploaded = time.monotonic()
    job = services.run_validation(job.pk, actor.pk)
    checked = time.monotonic()
    assert job.status == "VALIDATED" and job.created_count == ROWS and job.error_count == 0
    assert m.Item.objects.filter(organization=org).count() == 0  # the check wrote nothing
    services.start_commit(actor, job)
    job = services.run_commit(job.pk, actor.pk)
    done = time.monotonic()
    assert job.status == "COMPLETED" and m.Item.objects.filter(organization=org).count() == ROWS
    print(
        f"\nVOLUME rows={ROWS} upload={uploaded - started:.1f}s check={checked - uploaded:.1f}s "
        f"commit={done - checked:.1f}s"
    )
    assert uploaded - started < 60  # reading the file is cheap
    assert (checked - uploaded) * 1000 / ROWS < BUDGET_MS_PER_ROW
    assert (done - checked) * 1000 / ROWS < BUDGET_MS_PER_ROW
    again = services.create_job(actor, org, "ITEM", "ALL_OR_NOTHING", "again.xlsx", content)
    again = services.run_validation(again.pk, actor.pk)
    assert (again.created_count, again.updated_count, again.unchanged_count) == (0, 0, ROWS)
