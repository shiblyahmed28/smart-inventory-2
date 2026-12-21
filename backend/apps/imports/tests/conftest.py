"""Helpers for the imports tests. `two_orgs.a.user` holds every permission organization-wide."""

from __future__ import annotations

from typing import Any

import pytest

from apps.imports import services, workbook
from apps.imports.entities import ENTITIES
from apps.imports.models import ImportJob
from apps.masterdata import services as md


@pytest.fixture
def actor(two_orgs):
    return two_orgs.a.user


@pytest.fixture
def org(two_orgs):
    return two_orgs.a.organization


@pytest.fixture
def sheet(org):
    """`sheet("ITEM", [{...}, ...])` → bytes of an .xlsx file with those rows (keys are column keys)."""

    def build(entity: str, rows: list[dict[str, str]], columns: list[str] | None = None, organization=None) -> bytes:
        every = ENTITIES[entity].columns(organization or org)
        wanted = [c for c in every if columns is None or c.key in columns]
        return workbook.build_export(wanted, rows)

    return build


@pytest.fixture
def run(actor, org):
    """`run("UOM", content)` uploads, checks (dry run) and returns the job; `run(..., commit=True)` also commits."""

    def go(entity: str, content: bytes, mode: str = "ALL_OR_NOTHING", commit: bool = False, who=None) -> ImportJob:
        user = who or actor
        job = services.create_job(user, org, entity, mode, f"{entity.lower()}.xlsx", content)
        job = services.run_validation(job.pk, user.pk)
        if commit:
            services.start_commit(user, job)
            job = services.run_commit(job.pk, user.pk)
        return job

    return go


@pytest.fixture
def base_data(actor, org):
    """A unit, a category and an item type: what a new item needs."""
    uom = md.create_uom(actor, org, {"code": "PCS", "name_en": "Piece", "uom_class": "COUNT"})
    category = md.create_category(actor, org, {"code": "STATIONERY", "name_en": "Stationery", "sku_prefix": "STA"})
    item_type = md.create_item_type(actor, org, {"code": "CONSUMABLE", "name_en": "Consumable", "default_uom": uom.pk})
    return {"uom": uom, "category": category, "item_type": item_type}


def item_row(**over: Any) -> dict[str, str]:
    return {"name_en": "A4 paper", "category": "STATIONERY", "item_type": "CONSUMABLE", **over}
