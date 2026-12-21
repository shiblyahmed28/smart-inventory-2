from decimal import Decimal

import pytest

from core.common.tests.testapp.models import Widget
from core.organizations.tests.factories import make_org

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("urls")]


def test_decimals_are_strings_with_six_places(api):
    data = api.get("/numbers/").json()
    assert data == {"qty": "12.500000", "cost": "3.000000"}
    assert isinstance(data["qty"], str)
    assert Decimal(data["qty"]) == Decimal("12.5")


@pytest.fixture
def widgets():
    for i in range(7):
        Widget.objects.create(name=f"w{i}", organization=make_org("ORG-A" if i % 2 == 0 else f"ORG-{i}"))


def test_page_pagination_shape_and_max_size(api, widgets):
    body = api.get("/widgets/?page_size=3").json()
    assert set(body) == {"count", "next", "previous", "results"}
    assert body["count"] == 7 and len(body["results"]) == 3 and body["next"]
    assert api.get("/widgets/?page_size=9999").json()["count"] == 7  # capped at 200, not an error


def test_cursor_pagination_has_null_count(api, widgets):
    body = api.get("/widgets-cursor/?page_size=3").json()
    assert body["count"] is None and len(body["results"]) == 3 and body["next"]
    nxt = api.get(body["next"]).json()
    first_ids = {r["id"] for r in body["results"]}
    assert not first_ids & {r["id"] for r in nxt["results"]}


def test_filters_are_whitelisted(api, widgets):
    assert api.get("/widgets/?name=w2").json()["count"] == 1
    assert api.get("/widgets/?name__in=w1,w2").json()["count"] == 2
    assert api.get(f"/widgets/?organization_id={make_org('ORG-A').pk}").json()["count"] == 4
    # not whitelisted -> ignored, never reaches the ORM (no 500, no data probing)
    assert api.get("/widgets/?qty=999").json()["count"] == 7
    assert api.get("/widgets/?name__regex=.*").json()["count"] == 7


def test_search_and_ordering(api, widgets):
    assert api.get("/widgets/?search=w3").json()["count"] == 1
    names = [r["name"] for r in api.get("/widgets/?ordering=-name").json()["results"]]
    assert names == sorted(names, reverse=True)


def test_filter_with_a_malformed_value_is_400_not_500(api, urls):
    res = api.get("/widgets/?organization_id=not-a-uuid")
    assert res.status_code == 400
    assert res.json()["error"]["details"][0]["field"] == "organization_id"
    assert api.get("/widgets/?organization_id__in=not-a-uuid").status_code == 400


def test_boolean_filters_accept_true_false_in_any_case(api, widgets):
    from core.common.tests.testapp.models import Widget

    Widget.objects.filter(name="w0").update(is_active=False)
    assert api.get("/widgets/?is_active=false").json()["count"] == 1
    assert api.get("/widgets/?is_active=FALSE").json()["count"] == 1
    assert api.get("/widgets/?is_active=1").json()["count"] == 6
    assert api.get("/widgets/?is_active=maybe").status_code == 400


def test_an_empty_list_still_reports_count_zero(api):
    body = api.get("/widgets/").json()  # no widgets exist: `count` must be 0, not null
    assert body["count"] == 0 and body["results"] == []
