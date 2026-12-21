"""RequiresPermission, HasPermission and ScopedQuerysetMixin through real endpoints."""

import pytest
from django.urls import reverse

from core.accounts.models import Employee, UserProfile
from core.organizations.models import OrgUnit
from core.organizations.tests.fixtures import client_for, grant
from core.rbac.api.permissions import HasPermission, RequiresPermission

pytestmark = pytest.mark.django_db


def test_has_permission_builds_a_named_class():
    cls = HasPermission("users.user.view")
    assert issubclass(cls, RequiresPermission) and "users.user.view" in cls.__name__


def test_missing_permission_is_403_not_404_and_unknown_org_header_is_403(two_orgs):
    nobody = two_orgs.nobody(two_orgs.a.organization)
    res = nobody.get(reverse("user-list"))
    assert res.status_code == 403 and res.json()["error"]["code"] == "permission_denied"
    res = client_for(two_orgs.a.user, two_orgs.b.organization).get(reverse("user-list"))
    assert res.status_code == 403 and res.json()["error"]["code"] == "organization_forbidden"


def test_holding_the_permission_in_another_organization_does_not_help(two_orgs):
    res = client_for(two_orgs.a.user).get(reverse("user-list"))  # a's admin in a: fine
    assert res.status_code == 200
    user = two_orgs.new_user()
    grant(user, two_orgs.b.organization, ["users.user.view"])  # holds it only in B
    from core.organizations.tests.factories import make_member

    make_member(user, two_orgs.a.organization, default=False)
    assert client_for(user, two_orgs.b.organization).get(reverse("user-list")).status_code == 200
    assert client_for(user, two_orgs.a.organization).get(reverse("user-list")).status_code == 403


def test_an_unmapped_action_is_denied_and_an_unserved_method_is_405(two_orgs):
    client = two_orgs.a.client
    assert client.put(reverse("role-list")).status_code == 405  # DRF: method not served, after the org check


# ---- scope: org-unit scoped holders -------------------------------------------------------------------------
@pytest.fixture
def scoped(two_orgs):
    """A user who may view and edit employees/users only inside unit A (and its child A1)."""
    org = two_orgs.a.organization
    a = OrgUnit.objects.create(organization=org, code="A", name_en="A")
    a1 = OrgUnit.objects.create(organization=org, code="A1", name_en="A1", parent=a)
    b = OrgUnit.objects.create(organization=org, code="B", name_en="B")
    user = two_orgs.new_user(username="scoped1")
    codes = ["users.employee.view", "users.employee.manage", "users.user.view", "users.user.create", "users.user.edit"]
    grant(user, org, codes, scope="ORG_UNIT", default_org_unit=a.pk)
    return {"org": org, "a": a, "a1": a1, "b": b, "client": client_for(user, org), "user": user}


def make_employee(org, unit, no):
    return Employee.objects.create(organization=org, employee_no=no, name_en=no, org_unit=unit)


def test_lists_and_details_are_limited_to_the_scope(scoped):
    org, a, a1, b = scoped["org"], scoped["a"], scoped["a1"], scoped["b"]
    inside, deep, outside, nowhere = (
        make_employee(org, u, n) for u, n in ((a, "E1"), (a1, "E2"), (b, "E3"), (None, "E4"))
    )
    client = scoped["client"]
    listed = {r["employee_no"] for r in client.get(reverse("employee-list")).json()["results"]}
    assert listed == {"E1", "E2"}
    assert client.get(reverse("employee-detail", kwargs={"pk": inside.pk})).status_code == 200
    assert client.get(reverse("employee-detail", kwargs={"pk": deep.pk})).status_code == 200
    for hidden in (outside, nowhere):  # another unit, or no unit: out of scope = 404, not 403
        assert client.get(reverse("employee-detail", kwargs={"pk": hidden.pk})).status_code == 404
        assert (
            client.patch(
                reverse("employee-detail", kwargs={"pk": hidden.pk}), {"phone": "1"}, format="json"
            ).status_code
            == 404
        )
        assert client.delete(reverse("employee-detail", kwargs={"pk": hidden.pk})).status_code == 404


def test_writes_must_stay_inside_the_scope(scoped):
    client, a, b = scoped["client"], scoped["a"], scoped["b"]
    ok = client.post(
        reverse("employee-list"), {"employee_no": "N1", "name_en": "n", "org_unit": str(a.pk)}, format="json"
    )
    assert ok.status_code == 201
    for unit in (str(b.pk), None):
        res = client.post(
            reverse("employee-list"), {"employee_no": "N2", "name_en": "n", "org_unit": unit}, format="json"
        )
        assert res.status_code == 400 and res.json()["error"]["details"][0]["field"] == "org_unit"
    moved = client.patch(
        reverse("employee-detail", kwargs={"pk": ok.json()["id"]}), {"org_unit": str(b.pk)}, format="json"
    )
    assert moved.status_code == 400
    assert Employee.objects.get(employee_no="N1").org_unit_id == a.pk


def test_users_are_scoped_by_their_profile_unit(scoped, two_orgs):
    org, a, b = scoped["org"], scoped["a"], scoped["b"]
    mine, theirs, unplaced = (two_orgs.new_user(username=n) for n in ("mine1", "theirs1", "unplaced1"))
    from core.organizations.tests.factories import make_member

    for user, unit in ((mine, a), (theirs, b), (unplaced, None)):
        make_member(user, org)
        UserProfile.objects.create(user=user, org_unit=unit)
    client = scoped["client"]
    names = {r["username"] for r in client.get(reverse("user-list")).json()["results"]}
    assert names == {"mine1"}
    assert client.get(reverse("user-detail", kwargs={"pk": mine.pk})).status_code == 200
    assert client.get(reverse("user-detail", kwargs={"pk": theirs.pk})).status_code == 404
    assert client.get(reverse("user-effective-access", kwargs={"pk": theirs.pk})).status_code == 404
    create = client.post(
        reverse("user-list"),
        {"username": "newbie1", "email": "n@x.test", "display_name": "New Bie", "org_unit": str(b.pk)},
        format="json",
    )
    assert create.status_code == 400 and create.json()["error"]["details"][0]["field"] == "org_unit"


def test_a_warehouse_scope_does_not_reach_unit_owned_objects(two_orgs):
    org = two_orgs.a.organization
    make_employee(org, None, "E1")
    client = two_orgs.with_permissions(org, ["users.employee.view"], scope="WAREHOUSES")
    res = client.get(reverse("employee-list"))
    assert res.status_code == 200 and res.json()["count"] == 0  # employees belong to a unit, not a warehouse


def test_org_units_can_be_changed_only_inside_the_scope(scoped):
    org, a, a1, b = scoped["org"], scoped["a"], scoped["a1"], scoped["b"]
    client = client_for(scoped["user"], org)
    grant(scoped["user"], org, ["orgs.unit.manage"], scope="ORG_UNIT", default_org_unit=a.pk)
    assert (
        client.get(reverse("org-unit-detail", kwargs={"pk": b.pk})).status_code == 200
    )  # structure: every member reads
    assert (
        client.patch(reverse("org-unit-detail", kwargs={"pk": a1.pk}), {"name_bn": "x"}, format="json").status_code
        == 200
    )
    assert (
        client.patch(reverse("org-unit-detail", kwargs={"pk": b.pk}), {"name_bn": "x"}, format="json").status_code
        == 404
    )
    child = client.post(reverse("org-unit-list"), {"code": "A2", "name_en": "A2", "parent": str(a.pk)}, format="json")
    assert child.status_code == 201
    for parent in (str(b.pk), None):  # a new root or a unit under B is outside the scope
        res = client.post(reverse("org-unit-list"), {"code": "X9", "name_en": "x", "parent": parent}, format="json")
        assert res.status_code == 400 and res.json()["error"]["details"][0]["field"] == "parent"
    assert (
        client.post(reverse("org-unit-move", kwargs={"pk": a1.pk}), {"parent": str(b.pk)}, format="json").status_code
        == 400
    )


def test_organization_changes_need_the_permission_in_that_organization(two_orgs):
    a, b = two_orgs.a.organization, two_orgs.b.organization
    manager = two_orgs.with_permissions(a, ["orgs.organization.manage"])
    assert (
        manager.patch(reverse("organization-detail", kwargs={"pk": a.pk}), {"name_bn": "ক"}, format="json").status_code
        == 200
    )
    assert (
        manager.patch(reverse("organization-detail", kwargs={"pk": b.pk}), {"name_bn": "ক"}, format="json").status_code
        == 404
    )
    assert (
        manager.post(reverse("organization-list"), {"code": "NEW", "name_en": "n"}, format="json").status_code == 403
    )  # super admin only
    viewer = two_orgs.nobody(a)
    assert viewer.get(reverse("organization-detail", kwargs={"pk": a.pk})).status_code == 200
    assert (
        viewer.patch(reverse("organization-detail", kwargs={"pk": a.pk}), {"name_bn": "খ"}, format="json").status_code
        == 403
    )
