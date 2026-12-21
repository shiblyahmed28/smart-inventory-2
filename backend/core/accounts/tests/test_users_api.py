"""/users/: allowed (2xx), no permission (403), other organization (404), invalid input (400). Isolation: see
tests/isolation/test_accounts_isolation.py."""

import pytest
from django.urls import reverse

from core.accounts import services
from core.accounts.adapters.keycloak_admin import KeycloakAdminError, MockKeycloakAdmin
from core.accounts.models import User
from core.organizations.tests.factories import make_member

pytestmark = pytest.mark.django_db
BODY = {"username": "rahim", "email": "rahim@example.test", "display_name": "Abdur Rahim", "designation": "Engineer"}


def post(client, name, body=None, **kw):
    return client.post(reverse(name, kwargs=kw) if kw else reverse(name), body or {}, format="json")


@pytest.fixture
def admin(two_orgs):
    return two_orgs.super_client(two_orgs.a.organization)


def make_user(two_orgs):
    user, _ = services.create_user(two_orgs.super_admin, two_orgs.a.organization, dict(BODY))
    MockKeycloakAdmin.calls.clear()
    return user


def error(res):
    return res.json()["error"]


def test_super_admin_creates_a_user_and_lists_and_reads_it(two_orgs, admin):
    res = post(admin, "user-list", BODY)
    assert res.status_code == 201
    body = res.json()
    assert (body["username"], body["email"], body["designation"], body["invite_sent"], body["is_active"]) == (
        "rahim", "rahim@example.test", "Engineer", True, True,
    )  # fmt: skip
    assert "password" not in str(body).lower()
    listed = admin.get(reverse("user-list") + "?search=rahim").json()
    assert listed["count"] == 1 and listed["results"][0]["id"] == body["id"]
    assert admin.get(reverse("user-detail", kwargs={"pk": body["id"]})).json()["display_name"] == "Abdur Rahim"
    assert two_orgs.a.client.get(reverse("user-list")).json()["count"] == 2  # member_a and rahim; not B's, not root


def test_members_may_read_but_not_write(two_orgs):
    member = two_orgs.with_permissions(two_orgs.a.organization, ["users.user.view"])
    assert two_orgs.nobody(two_orgs.a.organization).get(reverse("user-list")).status_code == 403
    user = make_user(two_orgs)
    assert member.get(reverse("user-detail", kwargs={"pk": user.pk})).status_code == 200
    for res in (
        post(member, "user-list", {**BODY, "username": "x1y2"}),
        member.patch(reverse("user-detail", kwargs={"pk": user.pk}), {"phone": "1"}, format="json"),
        post(member, "user-deactivate", pk=user.pk),
        post(member, "user-reactivate", pk=user.pk),
        post(member, "user-reset-password", pk=user.pk),
    ):
        assert res.status_code == 403 and error(res)["code"] == "permission_denied"
    assert MockKeycloakAdmin.calls == []


def test_there_is_no_delete_endpoint(two_orgs, admin):
    user = make_user(two_orgs)
    assert admin.delete(reverse("user-detail", kwargs={"pk": user.pk})).status_code == 405
    assert User.objects.filter(pk=user.pk).exists()


def test_a_user_of_another_organization_is_404_everywhere(two_orgs, admin):
    foreign = two_orgs.b.user
    for res in (
        admin.get(reverse("user-detail", kwargs={"pk": foreign.pk})),
        admin.patch(reverse("user-detail", kwargs={"pk": foreign.pk}), {"phone": "1"}, format="json"),
        post(admin, "user-deactivate", pk=foreign.pk),
        post(admin, "user-reactivate", pk=foreign.pk),
        post(admin, "user-reset-password", pk=foreign.pk),
    ):
        assert res.status_code == 404
    assert MockKeycloakAdmin.calls == []
    assert foreign.pk not in {r["id"] for r in admin.get(reverse("user-list")).json()["results"]}


def test_invalid_input_is_400_with_the_field(admin, two_orgs):
    for body, field in [
        ({**BODY, "username": "A b"}, "username"),
        ({**BODY, "email": "nope"}, "email"),
        ({k: v for k, v in BODY.items() if k != "display_name"}, "display_name"),
        ({**BODY, "org_unit": "not-a-uuid"}, "org_unit"),
        ({**BODY, "username": two_orgs.a.user.username}, "username"),
    ]:
        res = post(admin, "user-list", body)
        assert res.status_code == 400 and error(res)["details"][0]["field"] == field, body
    assert MockKeycloakAdmin.calls == []


def test_keycloak_conflict_is_409_and_keycloak_down_is_503(admin):
    assert post(admin, "user-list", BODY).status_code == 201
    dup = post(admin, "user-list", {**BODY, "username": "other1"})  # same e-mail
    assert dup.status_code == 409 and error(dup)["code"] == "identity_conflict"
    MockKeycloakAdmin.fail_next["create_user"] = KeycloakAdminError("Keycloak is not reachable")
    down = post(admin, "user-list", {**BODY, "username": "other2", "email": "o2@example.test"})
    assert down.status_code == 503 and error(down)["code"] == "service_unavailable"


def test_update_deactivate_reactivate_and_reset(two_orgs, admin):
    user = make_user(two_orgs)
    url = reverse("user-detail", kwargs={"pk": user.pk})
    patched = admin.patch(url, {"display_name": "Abdur Rahim Khan", "phone": "017"}, format="json")
    assert (
        patched.status_code == 200
        and patched.json()["display_name"] == "Abdur Rahim Khan"
        and patched.json()["phone"] == "017"
    )
    assert admin.patch(url, {"email": "bad"}, format="json").status_code == 400
    assert admin.patch(url, {"username": "changed"}, format="json").json()["username"] == "rahim"  # fixed
    off = post(admin, "user-deactivate", pk=user.pk)
    assert off.status_code == 200 and off.json()["is_active"] is False
    assert [c[0] for c in MockKeycloakAdmin.calls][-2:] == ["set_enabled", "logout_user"]
    assert post(admin, "user-reset-password", pk=user.pk).status_code == 409  # inactive
    on = post(admin, "user-reactivate", pk=user.pk)
    assert on.status_code == 200 and on.json()["is_active"] is True
    reset = post(admin, "user-reset-password", pk=user.pk)
    assert reset.status_code == 204 and MockKeycloakAdmin.calls[-1][0] == "send_actions_email"
    assert admin.get(reverse("user-list") + "?is_active=false").json()["count"] == 0


def test_a_deactivated_user_can_no_longer_use_the_api(two_orgs, admin):
    from core.organizations.tests.fixtures import client_for

    user = make_user(two_orgs)
    client = client_for(user, two_orgs.a.organization)
    assert client.get(reverse("me")).status_code == 200
    post(admin, "user-deactivate", pk=user.pk)
    assert client.get(reverse("me")).status_code == 401


def test_the_admin_cannot_deactivate_themselves(two_orgs):
    org = two_orgs.a.organization
    make_member(two_orgs.super_admin, org, default=False)
    res = post(two_orgs.super_client(org), "user-deactivate", pk=two_orgs.super_admin.pk)
    assert res.status_code == 409 and error(res)["code"] == "cannot_deactivate_self"


def test_user_can_be_linked_to_an_employee_and_org_unit(two_orgs, admin):
    from core.organizations.models import OrgUnit

    unit = OrgUnit.objects.create(organization=two_orgs.a.organization, code="ICT", name_en="ICT")
    employee = admin.post(
        reverse("employee-list"), {"employee_no": "e-7", "name_en": "Abdur Rahim"}, format="json"
    ).json()
    res = post(admin, "user-list", {**BODY, "org_unit": str(unit.pk), "employee": employee["id"]})
    assert (
        res.status_code == 201 and res.json()["org_unit"] == str(unit.pk) and res.json()["employee"] == employee["id"]
    )
    taken = post(
        admin, "user-list", {**BODY, "username": "second", "email": "s@example.test", "employee": employee["id"]}
    )
    assert taken.status_code == 400 and error(taken)["details"][0]["code"] == "already_linked"
    unlink = admin.patch(reverse("user-detail", kwargs={"pk": res.json()["id"]}), {"employee": None}, format="json")
    assert unlink.json()["employee"] is None
