"""`GET /display-settings/`: the settings every member's interface needs."""

import pytest

from core.organizations.tests.fixtures import client_for, grant
from core.settings_registry.services import set_value

pytestmark = pytest.mark.django_db

URL = "/api/v1/display-settings/"


@pytest.fixture
def member(two_orgs, user_factory):
    user = user_factory()
    grant(user, two_orgs.a.organization, [], "ORGANIZATION")
    return client_for(user, two_orgs.a.organization)


def test_a_member_without_any_permission_reads_the_defaults(member):
    assert member.get(URL).json() == {
        "date_format": "DD/MM/YYYY",
        "bangla_digits": True,
        "bangla_numbers": [],
        "ft_in_units": [],
    }


def test_the_organizations_values_win(two_orgs, member):
    set_value(two_orgs.a.user, "org.date_format", "YYYY-MM-DD", organization=two_orgs.a.organization)
    set_value(two_orgs.a.user, "org.bangla_digits", False, organization=two_orgs.a.organization)
    assert member.get(URL).json() == {
        "date_format": "YYYY-MM-DD",
        "bangla_digits": False,
        "bangla_numbers": [],
        "ft_in_units": [],
    }


def test_another_organizations_values_do_not_leak(two_orgs, member):
    set_value(two_orgs.b.user, "org.date_format", "YYYY-MM-DD", organization=two_orgs.b.organization)
    assert member.get(URL).json()["date_format"] == "DD/MM/YYYY"


def test_a_non_member_is_refused(two_orgs, user_factory):
    assert client_for(user_factory(), two_orgs.a.organization).get(URL).status_code == 403


def test_the_numbers_to_show_in_bangla_are_this_organizations_only(two_orgs, member):
    body = {"doc_type": "requisition", "prefix": "REQ", "digits": "bangla"}
    assert two_orgs.b.client.post("/api/v1/number-series/", body, format="json").status_code == 201
    assert member.get(URL).json()["bangla_numbers"] == []
    assert two_orgs.a.client.post("/api/v1/number-series/", body, format="json").status_code == 201
    assert member.get(URL).json()["bangla_numbers"] == [r"^REQ\-\d{4}\-\d{6,}$"]
