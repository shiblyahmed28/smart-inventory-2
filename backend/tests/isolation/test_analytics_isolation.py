"""Organization isolation of the analytics endpoints (phase 8 audit): an object of B is nothing to A."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from django.utils import timezone

from apps.analytics.services import snapshots
from apps.inventory.tests.world import build_world
from core.organizations.tests.fixtures import client_for, grant

pytestmark = pytest.mark.django_db

EVERY = [
    "analytics.report.view", "analytics.report.export", "analytics.snapshot.view", "analytics.dashboard.view",
    "inventory.stock.view", "inventory.stock.view_value",
]  # fmt: skip


def admin(two_orgs: Any, organization: Any) -> Any:
    """A person with a seeded role's report access in this organization only."""
    user = two_orgs.new_user()
    grant(user, organization, EVERY, code="ORG_ADMIN")
    return client_for(user, organization)


@pytest.fixture
def both(two_orgs, monkeypatch) -> Any:
    """Each organization has stock received two months ago and a snapshot of that month."""
    today = timezone.localdate()
    then = timezone.now() - timedelta(days=today.day + 40)
    worlds, taken = [], []
    for side in (two_orgs.a, two_orgs.b):
        with monkeypatch.context() as past:
            past.setattr(timezone, "now", lambda: then)
            world = build_world(side.user, side.organization)
            world.receive(5)
        worlds.append(world)
        taken.append(snapshots.take(side.organization, timezone.localtime(then).date()))
    return two_orgs, worlds, taken


def test_snapshots_of_another_organization_are_not_found(both):
    two_orgs, _, (mine, theirs) = both
    for tail in ("lines", "statement"):
        url = f"/api/v1/snapshots/{theirs.pk}/{tail}/"
        assert two_orgs.b.client.get(url).status_code == 200, tail
        assert two_orgs.a.client.get(url).status_code == 404, tail
        assert client_for(two_orgs.a.user, two_orgs.b.organization).get(url).status_code == 403, tail
    listed = {row["id"] for row in two_orgs.a.client.get("/api/v1/snapshots/").json()["results"]}
    assert str(mine.pk) in listed and str(theirs.pk) not in listed


def test_saved_reports_and_executions_stay_with_their_organization(both):
    two_orgs, _, _ = both
    a = admin(two_orgs, two_orgs.a.organization)
    b = admin(two_orgs, two_orgs.b.organization)
    body = {"report": "stock_balance", "name": "Theirs"}
    saved = b.post("/api/v1/saved-reports/", body, format="json")
    assert saved.status_code == 201, saved.content
    b.post("/api/v1/reports/stock_balance/export/", {"format": "csv"}, format="json")
    execution = b.get("/api/v1/report-executions/").json()["results"][0]["id"]

    assert a.delete(f"/api/v1/saved-reports/{saved.json()['id']}/").status_code == 404
    assert a.get("/api/v1/saved-reports/").json()["results"] == []
    url = f"/api/v1/report-executions/{execution}/"
    assert b.get(url).status_code == 200
    assert a.get(url).status_code == 404
    assert a.post(f"{url}download-url/").status_code == 404
    assert a.get("/api/v1/report-executions/").json()["results"] == []


@pytest.mark.parametrize("url", ["/api/v1/dashboards/", "/api/v1/reports/", "/api/v1/search/?q=Pap"])
def test_naming_another_organization_is_refused(both, url):
    two_orgs, _, _ = both
    assert client_for(two_orgs.a.user, two_orgs.b.organization).get(url).status_code == 403


def test_reports_widgets_and_search_show_only_the_own_organization(both):
    two_orgs, (_, theirs), _ = both
    a = admin(two_orgs, two_orgs.a.organization)
    since = {"filters": {"date_from": str(timezone.localdate() - timedelta(days=200))}}
    found = a.post("/api/v1/reports/receipts_register/data/", since, format="json").json()
    assert found["count"] == 1
    assert a.get("/api/v1/dashboard-widgets/receipts_today/data/").status_code == 200
    foreign = {"warehouse": str(theirs.warehouse.pk)}
    assert a.get("/api/v1/dashboard-widgets/receipts_today/data/", foreign).status_code == 404
    hits = two_orgs.a.client.get("/api/v1/search/", {"q": "RCV"}).json()["groups"]
    documents = [x["path"] for g in hits if g["type"] == "documents" for x in g["results"]]
    assert len(documents) == 1 and str(theirs.org.pk) not in str(hits)
