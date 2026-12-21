"""/permissions/, /roles/, /role-assignments/ and /users/{id}/effective-access/: 2xx, 403, 404, 400."""

import pytest
from django.urls import reverse

from core.organizations.tests.factories import make_member
from core.organizations.tests.fixtures import client_for, grant
from core.rbac import selectors
from core.rbac.models import Role, RoleAssignment
from core.rbac.tests.helpers import role

pytestmark = pytest.mark.django_db
VIEW, EDIT = "users.user.view", "users.user.edit"


def call(client, method, name, body=None, **kw):
    url = reverse(name, kwargs=kw) if kw else reverse(name)
    return getattr(client, method)(url, body or {}, format="json") if method != "get" else client.get(url)


def error(res):
    return res.json()["error"]


@pytest.fixture
def admin(two_orgs):
    return two_orgs.a.client  # holds every permission in organization A


@pytest.fixture
def org(two_orgs):
    return two_orgs.a.organization


# ---- permissions ----------------------------------------------------------------------------------------------
def test_permission_catalogue_is_listed_for_role_viewers(two_orgs, admin, org):
    res = call(admin, "get", "permission-list")
    assert res.status_code == 200
    body = res.json()
    codes = {p["code"] for p in body}
    assert {"users.user.view", "rbac.assignment.manage"} <= codes
    sensitive = {p["code"] for p in body if p["is_sensitive"]}
    assert "rbac.role.edit" in sensitive and "users.user.view" not in sensitive
    assert all(p["name_en"] and p["name_bn"] for p in body)
    assert call(admin, "get", "permission-list").json() == body
    assert call(admin, "get", "permission-list").status_code == 200
    assert len(admin.get(reverse("permission-list") + "?module=rbac").json()) == 4
    assert call(two_orgs.nobody(org), "get", "permission-list").status_code == 403


# ---- roles ----------------------------------------------------------------------------------------------------
def test_role_lifecycle_and_permissions_endpoint(admin, org):
    res = call(
        admin, "post", "role-list", {"code": "keeper", "name_en": "Keeper", "name_bn": "কিপার", "permissions": [VIEW]}
    )
    assert res.status_code == 201
    body = res.json()
    assert (body["code"], body["is_system"], body["permissions"], body["default_scope_type"]) == (
        "KEEPER",
        False,
        [VIEW],
        "NONE",
    )
    pk = body["id"]
    assert call(admin, "get", "role-detail", pk=pk).json()["name_bn"] == "কিপার"
    patched = call(admin, "patch", "role-detail", {"name_en": "Store Keeper", "code": "IGNORED"}, pk=pk)
    assert (
        patched.status_code == 200
        and patched.json()["name_en"] == "Store Keeper"
        and patched.json()["code"] == "KEEPER"
    )
    assert call(admin, "get", "role-permissions", pk=pk).json() == {"permissions": [VIEW]}
    put = call(admin, "put", "role-permissions", {"permissions": [VIEW, EDIT]}, pk=pk)
    assert put.status_code == 200 and put.json() == {"permissions": [EDIT, VIEW]}
    assert call(admin, "get", "role-detail", pk=pk).json()["is_customized"] is True
    assert call(admin, "delete", "role-detail", pk=pk).json()["is_active"] is False
    assert call(admin, "post", "role-reactivate", pk=pk).json()["is_active"] is True
    listed = admin.get(reverse("role-list") + "?search=keeper").json()
    assert listed["count"] == 1 and listed["results"][0]["permissions"] == [EDIT, VIEW]
    assert Role.objects.filter(pk=pk).exists()


def test_role_input_errors_are_400(admin, org):
    role(org, "TAKEN", [VIEW])
    for body, field in [
        ({"name_en": "no code"}, "code"),
        ({"code": "bad code!", "name_en": "x"}, "code"),
        ({"code": "TAKEN", "name_en": "dup"}, "code"),
        ({"code": "NEW1", "name_en": "x", "permissions": ["no.such.code"]}, "permissions"),
        ({"code": "NEW2", "name_en": "x", "default_scope_type": "GALAXY"}, "default_scope_type"),
        (
            {
                "code": "NEW3",
                "name_en": "x",
                "default_org_unit": "00000000-0000-0000-0000-000000000000",
                "default_scope_type": "ORG_UNIT",
            },
            "default_org_unit",
        ),
    ]:
        res = call(admin, "post", "role-list", body)
        assert res.status_code == 400 and error(res)["details"][0]["field"] == field, body
    pk = Role.objects.get(code="TAKEN").pk
    assert call(admin, "put", "role-permissions", {}, pk=pk).status_code == 400
    assert call(admin, "put", "role-permissions", {"permissions": ["x.y.z"]}, pk=pk).status_code == 400


def test_role_endpoints_need_the_matching_permission(two_orgs, org):
    r = role(org, "R", [VIEW])
    viewer = two_orgs.with_permissions(org, ["rbac.role.view"])
    assert call(viewer, "get", "role-list").status_code == 200
    assert call(viewer, "get", "role-detail", pk=r.pk).status_code == 200
    assert call(viewer, "get", "role-permissions", pk=r.pk).status_code == 200
    for res in (
        call(viewer, "post", "role-list", {"code": "N", "name_en": "n"}),
        call(viewer, "patch", "role-detail", {"name_en": "n"}, pk=r.pk),
        call(viewer, "delete", "role-detail", pk=r.pk),
        call(viewer, "post", "role-reactivate", pk=r.pk),
        call(viewer, "put", "role-permissions", {"permissions": []}, pk=r.pk),
    ):
        assert res.status_code == 403 and error(res)["code"] == "permission_denied"
    nobody = two_orgs.nobody(org)
    assert call(nobody, "get", "role-list").status_code == 403


def test_a_role_editor_cannot_hand_out_permissions_they_do_not_hold(two_orgs, org):
    editor = two_orgs.with_permissions(org, ["rbac.role.view", "rbac.role.create", "rbac.role.edit", VIEW])
    ok = call(editor, "post", "role-list", {"code": "OK1", "name_en": "ok", "permissions": [VIEW]})
    assert ok.status_code == 201
    res = call(editor, "post", "role-list", {"code": "BAD1", "name_en": "bad", "permissions": [VIEW, EDIT]})
    assert res.status_code == 403 and error(res)["code"] == "cannot_grant"
    assert not Role.objects.filter(code="BAD1").exists()
    res = call(editor, "put", "role-permissions", {"permissions": [VIEW, "rbac.assignment.manage"]}, pk=ok.json()["id"])
    assert res.status_code == 403 and error(res)["code"] == "cannot_grant"
    assert call(editor, "get", "role-permissions", pk=ok.json()["id"]).json() == {"permissions": [VIEW]}


# ---- assignments -------------------------------------------------------------------------------------------------
def test_assignment_lifecycle(two_orgs, admin, org):
    target = two_orgs.new_user(username="target1")
    make_member(target, org)
    r = role(org, "KEEPER", [VIEW])
    res = call(
        admin,
        "post",
        "role-assignment-list",
        {"user": str(target.pk), "role": str(r.pk), "reason": "new job", "valid_to": "2099-12-31"},
    )
    assert res.status_code == 201
    body = res.json()
    assert (body["username"], body["role_code"], body["scope_mode"], body["is_active"], body["valid_to"]) == (
        "target1",
        "KEEPER",
        "INHERIT",
        True,
        "2099-12-31",
    )
    assert selectors.effective_scope(target, org, VIEW).granted
    pk = body["id"]
    assert call(admin, "get", "role-assignment-detail", pk=pk).json()["reason"] == "new job"
    patched = call(admin, "patch", "role-assignment-detail", {"reason": "changed", "valid_to": None}, pk=pk)
    assert patched.status_code == 200 and patched.json()["reason"] == "changed" and patched.json()["valid_to"] is None
    assert admin.get(reverse("role-assignment-list") + f"?user={target.pk}").json()["count"] == 1
    revoked = call(admin, "delete", "role-assignment-detail", pk=pk)
    assert revoked.status_code == 200 and revoked.json()["is_active"] is False and revoked.json()["revoked_at"]
    assert not selectors.effective_scope(target, org, VIEW).granted  # on the very next call
    assert RoleAssignment.objects.filter(pk=pk).exists()
    assert admin.get(reverse("role-assignment-list") + "?is_active=false").json()["count"] == 1


def test_assignment_input_errors_and_foreign_objects(two_orgs, admin, org):
    other = two_orgs.b.organization
    mine = role(org, "R", [VIEW])
    foreign_role = role(other, "R", [VIEW])
    outsider = two_orgs.b.user
    target = two_orgs.new_user(username="target2")
    make_member(target, org)
    for body, field in [
        ({"role": str(mine.pk)}, "user"),
        ({"user": str(target.pk)}, "role"),
        ({"user": str(outsider.pk), "role": str(mine.pk)}, "user"),  # member of B only
        ({"user": str(target.pk), "role": str(foreign_role.pk)}, "role"),
        ({"user": str(target.pk), "role": str(mine.pk), "scope_mode": "EVERYWHERE"}, "scope_mode"),
        ({"user": str(target.pk), "role": str(mine.pk), "scope_mode": "ORG_UNIT"}, "org_unit"),
        (
            {"user": str(target.pk), "role": str(mine.pk), "valid_from": "2030-02-01", "valid_to": "2030-01-01"},
            "valid_to",
        ),
        ({"user": "garbage", "role": str(mine.pk)}, "user"),
    ]:
        res = call(admin, "post", "role-assignment-list", body)
        assert res.status_code == 400 and error(res)["details"][0]["field"] == field, body
    theirs = RoleAssignment.objects.create(organization=other, user=outsider, role=foreign_role)
    assert call(admin, "get", "role-assignment-detail", pk=theirs.pk).status_code == 404
    assert call(admin, "delete", "role-assignment-detail", pk=theirs.pk).status_code == 404
    assert (
        call(admin, "post", "role-assignment-list", {"user": str(target.pk), "role": str(mine.pk)}).status_code == 201
    )
    assert (
        call(admin, "post", "role-assignment-list", {"user": str(target.pk), "role": str(mine.pk)}).status_code == 409
    )


def test_nobody_assigns_themselves_through_the_api(two_orgs, org):
    user = two_orgs.a.user  # holds every permission
    r = role(org, "R", [VIEW])
    res = call(two_orgs.a.client, "post", "role-assignment-list", {"user": str(user.pk), "role": str(r.pk)})
    assert res.status_code == 403 and error(res)["code"] == "self_assignment"
    own = RoleAssignment.objects.get(user=user)
    assert call(two_orgs.a.client, "delete", "role-assignment-detail", pk=own.pk).status_code == 403
    assert RoleAssignment.objects.get(pk=own.pk).is_active


def test_the_cant_grant_guard_through_the_api(two_orgs, org):
    granter = two_orgs.with_permissions(org, ["rbac.role.view", "rbac.assignment.manage", VIEW])
    target = two_orgs.new_user(username="target3")
    make_member(target, org)
    small = role(org, "SMALL", [VIEW])
    big = role(org, "BIG", [VIEW, EDIT])
    assert (
        call(granter, "post", "role-assignment-list", {"user": str(target.pk), "role": str(small.pk)}).status_code
        == 201
    )
    res = call(granter, "post", "role-assignment-list", {"user": str(target.pk), "role": str(big.pk)})
    assert res.status_code == 403 and error(res)["code"] == "cannot_grant"
    assert not selectors.effective_scope(target, org, EDIT).granted


def test_assignments_need_the_permissions(two_orgs, org):
    viewer = two_orgs.with_permissions(org, ["rbac.role.view"])
    assert call(viewer, "get", "role-assignment-list").status_code == 200
    assert call(viewer, "post", "role-assignment-list", {}).status_code == 403
    assert call(two_orgs.nobody(org), "get", "role-assignment-list").status_code == 403


# ---- effective access ------------------------------------------------------------------------------------------------
def test_effective_access_lists_assignments_and_permissions_with_scope(two_orgs, admin, org):
    from core.organizations.models import OrgUnit

    unit = OrgUnit.objects.create(organization=org, code="A", name_en="A")
    child = OrgUnit.objects.create(organization=org, code="A1", name_en="A1", parent=unit)
    target = two_orgs.new_user(username="target4")
    grant(target, org, [VIEW, "rbac.role.view"], scope="ORG_UNIT", default_org_unit=unit.pk)
    res = call(admin, "get", "user-effective-access", pk=target.pk)
    assert res.status_code == 200
    body = res.json()
    assert body["user"] == str(target.pk) and body["organization"] == str(org.pk) and not body["is_super_admin"]
    assert [a["role_code"] for a in body["assignments"]] == ["T2"] or len(body["assignments"]) == 1
    perms = {p["code"]: p for p in body["permissions"]}
    assert set(perms) == {VIEW, "rbac.role.view"}
    assert perms[VIEW]["everything"] is False and set(perms[VIEW]["org_unit_ids"]) == {str(unit.pk), str(child.pk)}
    assert call(two_orgs.nobody(org), "get", "user-effective-access", pk=target.pk).status_code == 403
    assert call(admin, "get", "user-effective-access", pk=two_orgs.b.user.pk).status_code == 404  # other organization


def test_effective_access_of_a_super_admin_is_everything(two_orgs, admin, org):
    make_member(two_orgs.super_admin, org, default=False)
    body = call(admin, "get", "user-effective-access", pk=two_orgs.super_admin.pk).json()
    assert body["is_super_admin"] and all(p["everything"] for p in body["permissions"]) and body["permissions"]


# ---- /me/ ----------------------------------------------------------------------------------------------------------
def test_me_lists_permissions_with_scope_and_matches_effective_scope(two_orgs, org):
    from core.organizations.models import OrgUnit

    unit = OrgUnit.objects.create(organization=org, code="A", name_en="A")
    user = two_orgs.new_user(username="mine2")
    grant(user, org, [VIEW, EDIT], scope="ORG_UNIT", default_org_unit=unit.pk)
    grant(user, org, ["rbac.role.view"], scope="ORGANIZATION")
    body = client_for(user, org).get(reverse("me")).json()
    assert body["permissions_organization"] == str(org.pk)
    listed = {p["code"]: p for p in body["permissions"]}
    assert set(listed) == {VIEW, EDIT, "rbac.role.view"}
    for code in (VIEW, EDIT, "rbac.role.view", "rbac.role.edit"):
        scope = selectors.effective_scope(user, org, code)
        if code in listed:
            assert (listed[code]["everything"], set(listed[code]["org_unit_ids"])) == (
                scope.everything,
                {str(i) for i in scope.org_unit_ids},
            )
        else:
            assert not scope.granted
    assert listed["rbac.role.view"]["everything"] is True and listed[VIEW]["everything"] is False


def test_me_follows_the_organization_header_and_is_empty_without_one(two_orgs, user_factory):
    user = two_orgs.new_user(username="multi1")
    grant(user, two_orgs.a.organization, [VIEW])
    grant(user, two_orgs.b.organization, ["rbac.role.view"])
    in_a = client_for(user, two_orgs.a.organization).get(reverse("me")).json()
    in_b = client_for(user, two_orgs.b.organization).get(reverse("me")).json()
    assert [p["code"] for p in in_a["permissions"]] == [VIEW] and [p["code"] for p in in_b["permissions"]] == [
        "rbac.role.view"
    ]
    drifter = client_for(user_factory(username="loner1")).get(reverse("me")).json()  # no membership at all
    assert drifter["permissions"] == [] and drifter["permissions_organization"] is None
    forbidden = client_for(user, "00000000-0000-0000-0000-000000000000").get(reverse("me"))  # unknown organization
    assert forbidden.status_code == 200 and forbidden.json()["permissions"] == []


def test_me_of_a_super_admin_lists_every_registered_permission(two_orgs):
    from core.rbac import registry

    body = client_for(two_orgs.super_admin, two_orgs.a.organization).get(reverse("me")).json()
    assert {p["code"] for p in body["permissions"]} == set(registry.codes())
    assert all(p["everything"] for p in body["permissions"])


# ---- users filtered by role ---------------------------------------------------------------------------------------
def test_users_can_be_filtered_by_the_role_they_hold(two_orgs, admin, org):
    keeper = role(org, "KEEPER", [VIEW])
    holder, other = two_orgs.new_user(username="holder1"), two_orgs.new_user(username="other1")
    for user in (holder, other):
        make_member(user, org)
    RoleAssignment.objects.create(organization=org, user=holder, role=keeper)
    res = admin.get(reverse("user-list") + f"?role={keeper.pk}")
    assert res.status_code == 200 and [u["username"] for u in res.json()["results"]] == ["holder1"]
    assert admin.get(reverse("user-list") + "?role=not-a-uuid").status_code == 400
    foreign = role(two_orgs.b.organization, "KEEPER", [VIEW])  # another organization's role matches nobody here
    assert admin.get(reverse("user-list") + f"?role={foreign.pk}").json()["count"] == 0


def test_assignments_are_limited_to_the_people_in_a_unit_scoped_viewers_reach(two_orgs, org):
    from core.accounts.models import UserProfile
    from core.rbac.tests.helpers import give, unit

    mine, other = unit(org, "MINE"), unit(org, "OTHER")
    viewer = two_orgs.new_user(username="viewer")
    grant(viewer, org, ["rbac.role.view"], "ORG_UNIT", default_org_unit=mine.pk)
    client = client_for(viewer, org)
    seen = {}
    for name, u in (("insider", mine), ("outsider", other)):
        person = two_orgs.new_user(username=name)
        make_member(person, org)
        UserProfile.objects.update_or_create(user=person, defaults={"org_unit": u})
        seen[name] = give(person, org, role(org, f"R-{name}", [VIEW]))
    ids = {r["id"] for r in call(client, "get", "role-assignment-list").json()["results"]}
    assert str(seen["insider"].pk) in ids and str(seen["outsider"].pk) not in ids
    assert call(client, "get", "role-assignment-detail", pk=seen["outsider"].pk).status_code == 404
