from typing import Any

import pytest

from core.common.exceptions import ValidationFailed
from core.organizations.tests.factories import make_org
from core.rbac import selectors, services
from core.rbac.models import Role
from core.rbac.tests.helpers import EDIT, VIEW, give, role, unit

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    return make_org("ORG-A")


@pytest.fixture
def root(user_factory):
    return user_factory(username="root", is_super_admin=True)


def test_create_role(org, root):
    a = unit(org, "A")
    r = services.create_role(
        root, org, {"code": "keeper", "name_en": "Keeper", "name_bn": "কিপার", "default_scope_type": "ORG_UNIT",
                    "default_org_unit": a.pk, "permissions": [EDIT, VIEW, VIEW]},
    )  # fmt: skip
    assert (r.code, r.organization, r.default_org_unit, r.is_system, r.is_active, r.is_customized) == (
        "KEEPER",
        org,
        a,
        False,
        True,
        False,
    )
    assert selectors.role_permission_codes(r) == [EDIT, VIEW]


def test_role_input_errors(org, root):
    role(org, "R", [VIEW])
    other = make_org("ORG-B")
    foreign_unit = unit(other, "X")
    bad: list[tuple[dict[str, Any], str]] = [
        ({"name_en": "x"}, "code"),
        ({"code": "N"}, "name_en"),
        ({"code": "r", "name_en": "dup"}, "code"),
        ({"code": "N", "name_en": "x", "permissions": ["no.such.code"]}, "permissions"),
        ({"code": "N", "name_en": "x", "default_scope_type": "GALAXY"}, "default_scope_type"),
        (
            {"code": "N", "name_en": "x", "default_scope_type": "ORG_UNIT", "default_org_unit": foreign_unit.pk},
            "default_org_unit",
        ),
    ]
    for data, field in bad:
        with pytest.raises(ValidationFailed) as error:
            services.create_role(root, org, data)
        assert error.value.details[0]["field"] == field, data
    assert Role.objects.for_org(org).count() == 1  # nothing half-created


def test_same_code_in_two_organizations_is_fine(org):
    other = make_org("ORG-B")
    role(org, "KEEPER", [VIEW])
    role(other, "KEEPER", [VIEW])


def test_update_role_changes_permissions_and_marks_it_customized(org, root, user_factory):
    r = role(org, "R", [VIEW])
    user = user_factory()
    give(user, org, r)
    assert selectors.effective_scope(user, org, EDIT).granted is False
    services.update_role(root, r, {"permissions": [EDIT], "name_bn": "আর", "code": "IGNORED"})
    r.refresh_from_db()
    assert (r.code, r.name_bn, r.is_customized) == ("R", "আর", True)
    assert selectors.role_permission_codes(r) == [EDIT]
    assert selectors.effective_scope(user, org, EDIT).granted and not selectors.effective_scope(user, org, VIEW).granted


def test_renaming_does_not_mark_a_role_customized(org, root):
    r = role(org, "R", [VIEW])
    services.update_role(root, r, {"name_en": "Renamed"})
    r.refresh_from_db()
    assert r.name_en == "Renamed" and not r.is_customized


def test_update_role_scope_and_validation(org, root):
    a, b = unit(org, "A"), unit(org, "B")
    r = role(org, "R", [VIEW], "ORG_UNIT", default_org_unit=a.pk)
    services.update_role(root, r, {"default_org_unit": b.pk})
    r.refresh_from_db()
    assert r.default_org_unit == b
    services.update_role(root, r, {"default_scope_type": "ORGANIZATION"})
    r.refresh_from_db()
    assert r.default_scope_type == "ORGANIZATION" and r.default_org_unit is None
    services.update_role(root, r, {"default_scope_type": "ORG_UNIT"})  # unit chosen per assignment
    r.refresh_from_db()
    assert r.default_scope_type == "ORG_UNIT" and r.default_org_unit is None
    with pytest.raises(ValidationFailed):
        services.update_role(root, r, {"permissions": ["no.such.code"]})
    with pytest.raises(ValidationFailed):
        services.update_role(root, r, {"name_en": " "})


def test_role_scope_change_is_seen_by_holders_on_the_next_call(org, root, user_factory):
    a, b = unit(org, "A"), unit(org, "B")
    r = role(org, "R", [VIEW], "ORG_UNIT", default_org_unit=a.pk)
    user = user_factory()
    give(user, org, r)
    assert selectors.effective_scope(user, org, VIEW).org_unit_ids == {a.pk}
    services.update_role(root, r, {"default_org_unit": b.pk})
    assert selectors.effective_scope(user, org, VIEW).org_unit_ids == {b.pk}


def test_roles_are_deactivated_never_deleted(org, root):
    r = role(org, "R", [VIEW])
    services.set_role_active(root, r, False)
    r.refresh_from_db()
    assert not r.is_active and Role.objects.filter(pk=r.pk).exists()
