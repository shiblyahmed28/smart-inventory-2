"""Units written as feet and inches (CR-103): the setting and who is told about it."""

from __future__ import annotations

import pytest

from apps.masterdata import services as md
from core.common.exceptions import ValidationFailed

FEET = {"code": "FT", "name_en": "Foot", "uom_class": "LENGTH", "decimals_allowed": True}


def test_a_length_unit_with_decimals_may_be_written_as_feet_inches(two_orgs):
    client = two_orgs.a.client
    made = client.post("/api/v1/uoms/", {**FEET, "display_format": "ft-in"}, format="json")
    assert made.status_code == 201 and made.json()["display_format"] == "ft-in"
    assert client.get("/api/v1/display-settings/").json()["ft_in_units"] == ["FT"]
    assert two_orgs.b.client.get("/api/v1/display-settings/").json()["ft_in_units"] == []
    changed = client.patch(f"/api/v1/uoms/{made.json()['id']}/", {"display_format": "decimal"}, format="json")
    assert changed.status_code == 200
    assert client.get("/api/v1/display-settings/").json()["ft_in_units"] == []


def test_a_unit_is_decimal_unless_said_otherwise(actor, org, make_uom):
    assert make_uom("M", "LENGTH").display_format == "decimal"


@pytest.mark.parametrize("wrong", [{"uom_class": "WEIGHT"}, {"decimals_allowed": False}])
def test_feet_inches_is_refused_for_any_other_unit(actor, org, wrong):
    with pytest.raises(ValidationFailed):
        md.create_uom(actor, org, {**FEET, **wrong, "display_format": "ft-in"})


def test_a_format_that_does_not_exist_is_refused(two_orgs):
    refused = two_orgs.a.client.post("/api/v1/uoms/", {**FEET, "display_format": "yards"}, format="json")
    assert refused.status_code == 400
