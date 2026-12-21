import pytest
from django.urls import reverse

from core.accounts.models import UserPreferences
from core.organizations.tests.fixtures import client_for

pytestmark = pytest.mark.django_db
URL = "me-preferences"


def test_defaults_then_round_trip(user_factory):
    user = user_factory()
    client = client_for(user)
    defaults = client.get(reverse(URL)).json()
    assert defaults == {
        "language": "en", "theme": "classic", "primary_color": "", "background_color": "", "text_color": "",
        "density": "comfortable", "saved_filters": {}, "dashboard_layout_id": "",
    }  # fmt: skip
    assert not UserPreferences.objects.filter(user=user).exists()  # reading creates nothing
    patch = {
        "language": "bn", "theme": "dark", "primary_color": "#1f4e79", "density": "compact",
        "saved_filters": {"stock": {"warehouse": "w1", "low": True}}, "dashboard_layout_id": "ops-1",
    }  # fmt: skip
    res = client.patch(reverse(URL), patch, format="json")
    assert res.status_code == 200
    again = client.get(reverse(URL)).json()
    assert again == res.json()
    assert (again["language"], again["theme"], again["primary_color"], again["density"]) == (
        "bn",
        "dark",
        "#1F4E79",
        "compact",
    )
    assert again["saved_filters"] == {"stock": {"warehouse": "w1", "low": True}}
    me = client.get(reverse("me")).json()
    assert me["preferences"] == again and me["profile"]["designation"] == ""


def test_patch_is_partial_and_clears_colours(user_factory):
    client = client_for(user_factory())
    client.patch(reverse(URL), {"theme": "green", "primary_color": "#2E7D32"}, format="json")
    res = client.patch(reverse(URL), {"primary_color": ""}, format="json").json()
    assert res["theme"] == "green" and res["primary_color"] == ""


@pytest.mark.parametrize(
    "body",
    [
        {"language": "fr"}, {"theme": "neon"}, {"density": "tiny"}, {"primary_color": "blue"},
        {"saved_filters": "text"}, {"dashboard_layout_id": "x" * 65},
        {"background_color": "#FFFFFF", "text_color": "#EEEEEE"},  # unreadable
    ],
)  # fmt: skip
def test_invalid_preferences_are_400(user_factory, body):
    res = client_for(user_factory()).patch(reverse(URL), body, format="json")
    assert res.status_code == 400


def test_everyone_edits_only_their_own_preferences(user_factory):
    a, b = user_factory(), user_factory()
    client_for(a).patch(reverse(URL), {"theme": "dark"}, format="json")
    assert client_for(b).get(reverse(URL)).json()["theme"] == "classic"


def test_anonymous_is_refused():
    from rest_framework.test import APIClient

    assert APIClient().get(reverse(URL)).status_code == 401
    assert APIClient().patch(reverse(URL), {}, format="json").status_code == 401
