import pytest
from django.urls import reverse

from core.organizations.models import OrgUnit

pytestmark = pytest.mark.django_db


def post(client, name, body=None, **kw):
    return client.post(reverse(name, kwargs=kw) if kw else reverse(name), body or {}, format="json")


@pytest.fixture
def admin(two_orgs):
    return two_orgs.super_client(two_orgs.a.organization)


def test_employee_lifecycle(two_orgs, admin):
    unit = OrgUnit.objects.create(organization=two_orgs.a.organization, code="ACC", name_en="Accounts")
    res = post(
        admin,
        "employee-list",
        {
            "employee_no": "emp-1",
            "name_en": "Nasrin Akter",
            "name_bn": "নাসরীন আক্তার",
            "org_unit": str(unit.pk),
            "email": "N@X.test",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert (body["employee_no"], body["org_unit"], body["email"], body["user"], body["is_active"]) == (
        "EMP-1",
        str(unit.pk),
        "n@x.test",
        None,
        True,
    )
    url = reverse("employee-detail", kwargs={"pk": body["id"]})
    patched = admin.patch(
        url, {"designation": "Officer", "employee_no": "IGNORED", "user": str(two_orgs.a.user.pk)}, format="json"
    )
    assert patched.status_code == 200 and patched.json()["employee_no"] == "EMP-1"
    assert patched.json()["designation"] == "Officer" and patched.json()["user"] == str(two_orgs.a.user.pk)
    assert admin.delete(url).json()["is_active"] is False
    assert post(admin, "employee-reactivate", pk=body["id"]).json()["is_active"] is True
    assert two_orgs.a.client.get(reverse("employee-list") + "?search=nasrin").json()["count"] == 1
    assert admin.get(reverse("employee-list") + "?user=" + str(two_orgs.a.user.pk)).json()["count"] == 1


def test_employee_input_errors(two_orgs, admin):
    foreign_unit = OrgUnit.objects.create(organization=two_orgs.b.organization, code="X", name_en="x")
    post(admin, "employee-list", {"employee_no": "E1", "name_en": "One"})
    for body, field in [
        ({"name_en": "no number"}, "employee_no"),
        ({"employee_no": "bad number!", "name_en": "x"}, "employee_no"),
        ({"employee_no": "E2"}, "name_en"),
        ({"employee_no": "e1", "name_en": "dup"}, "employee_no"),
        ({"employee_no": "E3", "name_en": "x", "org_unit": str(foreign_unit.pk)}, "org_unit"),
        ({"employee_no": "E4", "name_en": "x", "user": str(two_orgs.b.user.pk)}, "user"),
        ({"employee_no": "E5", "name_en": "x", "email": "nope"}, "email"),
    ]:
        res = post(admin, "employee-list", body)
        assert res.status_code == 400 and res.json()["error"]["details"][0]["field"] == field, body


def test_a_user_links_to_one_employee_per_organization(two_orgs, admin):
    user = str(two_orgs.a.user.pk)
    assert post(admin, "employee-list", {"employee_no": "E1", "name_en": "One", "user": user}).status_code == 201
    again = post(admin, "employee-list", {"employee_no": "E2", "name_en": "Two", "user": user})
    assert again.status_code == 400 and again.json()["error"]["details"][0]["code"] == "already_linked"


def test_members_read_but_cannot_write_employees(two_orgs, admin):
    emp = post(admin, "employee-list", {"employee_no": "E1", "name_en": "One"}).json()
    org = two_orgs.a.organization
    member = two_orgs.with_permissions(org, ["users.employee.view"])
    nobody = two_orgs.nobody(org)
    assert nobody.get(reverse("employee-list")).status_code == 403
    assert member.get(reverse("employee-list")).status_code == 200
    assert post(member, "employee-list", {"employee_no": "E9", "name_en": "x"}).status_code == 403
    url = reverse("employee-detail", kwargs={"pk": emp["id"]})
    assert member.patch(url, {"phone": "1"}, format="json").status_code == 403
    assert member.delete(url).status_code == 403
    assert post(member, "employee-reactivate", pk=emp["id"]).status_code == 403
