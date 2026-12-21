"""Phase 1 review B1: editing a role is held to the same can't-grant rules as assigning it."""

import pytest

from core.common.exceptions import PermissionDeniedError
from core.organizations.tests.factories import make_member, make_org
from core.rbac import services
from core.rbac.tests.helpers import EDIT, VIEW, give, role, unit

pytestmark = pytest.mark.django_db

ROLE_EDIT = "rbac.role.edit"


@pytest.fixture
def org():
    return make_org("ORG-A")


@pytest.fixture
def people(user_factory, org):
    out = {n: user_factory(username=n, is_super_admin=n == "root") for n in ("root", "sumi", "boss", "abul")}
    for u in out.values():
        make_member(u, org)
    return out


@pytest.fixture
def setup(people, org):
    a, b = unit(org, "A"), unit(org, "B")
    editor = role(org, "EDITOR", [ROLE_EDIT, VIEW, EDIT], "ORG_UNIT", default_org_unit=a.pk)
    give(people["sumi"], org, editor)  # sumi edits roles, but only inside unit A
    wide = role(org, "WIDE", [VIEW], "ORGANIZATION")
    give(people["abul"], org, wide)  # held organization-wide
    narrow = role(org, "NARROW", [VIEW], "ORG_UNIT", default_org_unit=b.pk)
    return {"a": a, "b": b, "editor": editor, "wide": wide, "narrow": narrow}


def _raises(code):
    class _Ctx:
        def __enter__(self):
            self.cm = pytest.raises(PermissionDeniedError)
            self.info = self.cm.__enter__()
            return self.info

        def __exit__(self, *exc):
            ok = self.cm.__exit__(*exc)
            assert self.info.value.code == code
            return ok

    return _Ctx()


def test_a_unit_scoped_editor_cannot_widen_a_roles_scope(people, setup):
    with _raises("cannot_grant"):
        services.update_role(people["sumi"], setup["narrow"], {"default_scope_type": "ORGANIZATION"})
    setup["narrow"].refresh_from_db()
    assert setup["narrow"].default_scope_type == "ORG_UNIT"


def test_a_unit_scoped_editor_cannot_change_a_role_that_others_hold_organization_wide(people, setup):
    with _raises("cannot_grant"):
        services.update_role(people["sumi"], setup["wide"], {"permissions": [VIEW, EDIT]})
    with _raises("cannot_grant"):
        services.set_role_active(people["sumi"], setup["wide"], False)
    setup["wide"].refresh_from_db()
    assert setup["wide"].is_active


def test_nobody_edits_a_role_they_hold_themselves(people, setup):
    with _raises("self_assignment"):
        services.update_role(people["sumi"], setup["editor"], {"default_scope_type": "ORGANIZATION"})
    with _raises("self_assignment"):
        services.set_role_active(people["sumi"], setup["editor"], False)


def test_a_new_role_cannot_reach_further_than_its_creator(people, setup):
    with _raises("cannot_grant"):
        services.create_role(
            people["sumi"], people["sumi"].memberships.first().organization,
            {"code": "X", "name_en": "X", "permissions": [VIEW], "default_scope_type": "ORGANIZATION"},
        )  # fmt: skip


def test_an_organization_wide_editor_may_edit_roles_they_do_not_hold(people, org, setup):
    boss_role = role(org, "BOSS", [ROLE_EDIT, VIEW, EDIT], "ORGANIZATION")
    give(people["boss"], org, boss_role)
    services.update_role(people["boss"], setup["narrow"], {"default_scope_type": "ORGANIZATION"})
    services.update_role(people["boss"], setup["wide"], {"permissions": [VIEW, EDIT]})
    services.set_role_active(people["boss"], setup["wide"], False)
    setup["wide"].refresh_from_db()
    assert not setup["wide"].is_active


def test_widening_is_refused_even_when_the_role_is_inside_the_editors_own_unit(people, setup):
    mine = role_in(setup)
    with _raises("cannot_grant"):
        services.update_role(people["sumi"], mine, {"default_scope_type": "ORGANIZATION"})
    mine.refresh_from_db()
    assert mine.default_scope_type == "ORG_UNIT"


def role_in(setup):
    from core.rbac.tests.helpers import role as make_role

    return make_role(setup["a"].organization, "INA", [VIEW], "ORG_UNIT", default_org_unit=setup["a"].pk)
