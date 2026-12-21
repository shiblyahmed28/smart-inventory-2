"""User administration through the Keycloak admin adapter (MockKeycloakAdmin records every call)."""

import logging

import pytest
from django.db import IntegrityError

from core.accounts import services
from core.accounts.adapters.keycloak_admin import KeycloakAdminError, MockKeycloakAdmin
from core.accounts.models import Employee, User, UserProfile
from core.accounts.tests.fixtures import register_in_keycloak
from core.common.exceptions import ConflictError, PermissionDeniedError, ServiceUnavailable, ValidationFailed
from core.organizations.models import OrganizationMembership
from core.organizations.tests.factories import make_member, make_org

pytestmark = pytest.mark.django_db
NEW = {"username": "rahim", "email": "Rahim@Example.test", "display_name": "Abdur Rahim", "designation": "Engineer"}


def names(method):
    return [call for call in MockKeycloakAdmin.calls if call[0] == method]


@pytest.fixture
def admin(user_factory):
    return user_factory(username="boss", is_super_admin=True)


@pytest.fixture
def org():
    return make_org("ORG-A")


# ---- create --------------------------------------------------------------------------------------------------
def test_create_user_keycloak_first_then_local_with_membership_profile_and_preferences(admin, org):
    user, invite_sent = services.create_user(admin, org, dict(NEW))
    assert invite_sent is True
    assert [c[0] for c in MockKeycloakAdmin.calls] == ["create_user", "send_actions_email"]
    assert MockKeycloakAdmin.calls[1][1] == (user.keycloak_sub, ("UPDATE_PASSWORD",))
    assert user.keycloak_sub in MockKeycloakAdmin.accounts  # the local `sub` is the Keycloak id
    assert (user.username, user.email, user.display_name) == ("rahim", "rahim@example.test", "Abdur Rahim")
    assert MockKeycloakAdmin.accounts[user.keycloak_sub]["first_name"] == "Abdur"
    assert MockKeycloakAdmin.accounts[user.keycloak_sub]["last_name"] == "Rahim"
    assert user.profile.designation == "Engineer" and user.preferences.language == "en"
    membership = OrganizationMembership.objects.get(user=user, organization=org)
    assert membership.is_active and membership.is_default


def test_if_the_local_insert_fails_the_keycloak_user_is_removed(admin, org, monkeypatch):
    def boom(*args, **kwargs):
        raise IntegrityError("simulated failure of the local insert")

    monkeypatch.setattr(UserProfile.objects, "create", boom)
    with pytest.raises(IntegrityError):
        services.create_user(admin, org, dict(NEW))
    assert [c[0] for c in MockKeycloakAdmin.calls] == ["create_user", "delete_user_by_id"]
    assert MockKeycloakAdmin.accounts == {}  # compensated
    assert not User.objects.filter(username="rahim").exists()  # and nothing is left locally


def test_a_failed_compensation_is_logged_not_raised_over_the_original_error(admin, org, monkeypatch, caplog):
    monkeypatch.setattr(UserProfile.objects, "create", lambda **kw: (_ for _ in ()).throw(IntegrityError("x")))
    MockKeycloakAdmin.fail_next["delete_user_by_id"] = KeycloakAdminError("down", status=None)
    with pytest.raises(IntegrityError), caplog.at_level(logging.ERROR):
        services.create_user(admin, org, dict(NEW))
    assert "remove it by hand" in caplog.text


def test_keycloak_conflict_is_409_and_nothing_is_created_locally(admin, org):
    services.create_user(admin, org, dict(NEW))
    other = {**NEW, "username": "rahim2"}  # same e-mail, new username: Keycloak refuses
    with pytest.raises(ConflictError) as error:
        services.create_user(admin, org, other)
    assert error.value.code == "identity_conflict"
    assert not User.objects.filter(username="rahim2").exists()


def test_keycloak_down_is_503_and_nothing_is_created(admin, org):
    MockKeycloakAdmin.fail_next["create_user"] = KeycloakAdminError("Keycloak is not reachable")
    with pytest.raises(ServiceUnavailable):
        services.create_user(admin, org, dict(NEW))
    assert not User.objects.filter(username="rahim").exists()


def test_invite_failure_keeps_the_account_and_reports_it(admin, org):
    MockKeycloakAdmin.fail_next["send_actions_email"] = KeycloakAdminError("smtp down", status=500)
    user, invite_sent = services.create_user(admin, org, dict(NEW))
    assert invite_sent is False and User.objects.filter(pk=user.pk).exists()
    _, no_invite = services.create_user(
        admin, org, {**NEW, "username": "karim", "email": "k@example.test", "send_invite": False}
    )
    assert no_invite is False and len(names("send_actions_email")) == 1


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"username": "A b"}, "username"),
        ({"username": "ab"}, "username"),
        ({"email": ""}, "email"),
        ({"email": "not-an-email"}, "email"),
        ({"display_name": " "}, "display_name"),
        ({"org_unit": "00000000-0000-0000-0000-000000000000"}, "org_unit"),
        ({"employee": "00000000-0000-0000-0000-000000000000"}, "employee"),
    ],
)
def test_invalid_input_is_refused_before_keycloak_is_called(admin, org, change, field):
    with pytest.raises(ValidationFailed) as error:
        services.create_user(admin, org, {**NEW, **change})
    assert error.value.details[0]["field"] == field
    assert MockKeycloakAdmin.calls == []


def test_duplicate_local_username_is_refused(admin, org, user_factory):
    user_factory(username="rahim")
    with pytest.raises(ValidationFailed) as error:
        services.create_user(admin, org, dict(NEW))
    assert error.value.details[0]["code"] == "duplicate"


def test_creating_with_an_employee_links_it(admin, org):
    employee = services.create_employee(admin, org, {"employee_no": "e-1", "name_en": "Abdur Rahim"})
    user, _ = services.create_user(admin, org, {**NEW, "employee": employee.pk})
    employee.refresh_from_db()
    assert employee.user_id == user.pk


def test_no_password_appears_in_logs_during_user_creation(admin, org, caplog):
    with caplog.at_level(logging.DEBUG):
        services.create_user(admin, org, dict(NEW))
        MockKeycloakAdmin.fail_next["send_actions_email"] = KeycloakAdminError("boom", status=500)
        services.create_user(admin, org, {**NEW, "username": "karim", "email": "k@example.test"})
    text = caplog.text.lower()
    assert "password" not in text.replace("update_password", "")  # only the action name may be mentioned
    for _, args in MockKeycloakAdmin.calls:
        assert not any("pass" in str(arg).lower().replace("update_password", "") for arg in args)


# ---- update ---------------------------------------------------------------------------------------------------
def test_update_user_changes_keycloak_and_local(admin, org):
    user, _ = services.create_user(admin, org, dict(NEW))
    MockKeycloakAdmin.calls.clear()
    services.update_user(
        admin, org, user, {"display_name": "Abdur Rahim Khan", "phone": "017", "email": "new@example.test"}
    )
    user.refresh_from_db()
    assert user.display_name == "Abdur Rahim Khan" and user.profile.phone == "017"
    assert names("update_user")[0][1] == (user.keycloak_sub, "new@example.test", "Abdur Rahim", "Khan")


def test_profile_only_change_does_not_call_keycloak(admin, org):
    user, _ = services.create_user(admin, org, dict(NEW))
    MockKeycloakAdmin.calls.clear()
    services.update_user(admin, org, user, {"designation": "Manager"})
    assert MockKeycloakAdmin.calls == []


def test_update_is_rolled_back_when_keycloak_refuses(admin, org):
    user, _ = services.create_user(admin, org, dict(NEW))
    MockKeycloakAdmin.fail_next["update_user"] = KeycloakAdminError("down")
    with pytest.raises(ServiceUnavailable):
        services.update_user(admin, org, user, {"display_name": "Someone Else"})
    user.refresh_from_db()
    assert user.display_name == "Abdur Rahim"


def test_only_a_super_admin_changes_a_super_admin(org, user_factory):
    target = user_factory(is_super_admin=True)
    with pytest.raises(PermissionDeniedError):
        services.update_user(user_factory(), org, target, {"phone": "1"})


# ---- deactivate / reactivate / reset ---------------------------------------------------------------------------
def test_deactivate_disables_in_keycloak_and_logs_the_user_out(admin, org):
    user, _ = services.create_user(admin, org, dict(NEW))
    MockKeycloakAdmin.calls.clear()
    services.deactivate_user(admin, user)
    user.refresh_from_db()
    assert user.is_active is False
    assert [c[0] for c in MockKeycloakAdmin.calls] == ["set_enabled", "logout_user"]
    assert MockKeycloakAdmin.calls[0][1] == (user.keycloak_sub, False)
    assert MockKeycloakAdmin.accounts[user.keycloak_sub]["enabled"] is False
    assert User.objects.filter(pk=user.pk).exists()  # never deleted


def test_deactivate_is_rolled_back_if_logout_fails(admin, org):
    user, _ = services.create_user(admin, org, dict(NEW))
    MockKeycloakAdmin.fail_next["logout_user"] = KeycloakAdminError("down")
    with pytest.raises(ServiceUnavailable):
        services.deactivate_user(admin, user)
    user.refresh_from_db()
    assert user.is_active is True


def test_cannot_deactivate_yourself_or_a_super_admin_as_a_normal_user(admin, user_factory):
    with pytest.raises(ConflictError) as error:
        services.deactivate_user(admin, admin)
    assert error.value.code == "cannot_deactivate_self"
    with pytest.raises(PermissionDeniedError):
        services.deactivate_user(user_factory(), admin)


def test_reactivate_enables_in_keycloak(admin, org):
    user, _ = services.create_user(admin, org, dict(NEW))
    services.deactivate_user(admin, user)
    services.reactivate_user(admin, user)
    user.refresh_from_db()
    assert user.is_active is True and MockKeycloakAdmin.accounts[user.keycloak_sub]["enabled"] is True


def test_reset_password_sends_the_keycloak_email_and_never_a_password(admin, org):
    user, _ = services.create_user(admin, org, dict(NEW))
    MockKeycloakAdmin.calls.clear()
    services.send_reset_password(admin, user)
    assert MockKeycloakAdmin.calls == [("send_actions_email", (user.keycloak_sub, ("UPDATE_PASSWORD",)))]


def test_reset_password_for_inactive_or_mailless_users_is_refused(admin, org, user_factory):
    user, _ = services.create_user(admin, org, dict(NEW))
    services.deactivate_user(admin, user)
    with pytest.raises(ConflictError):
        services.send_reset_password(admin, user)
    no_mail = register_in_keycloak(user_factory(email=""))
    with pytest.raises(ValidationFailed):
        services.send_reset_password(admin, no_mail)


def test_a_user_in_two_organizations_keeps_one_keycloak_identity(admin, org):
    other = make_org("ORG-B")
    user, _ = services.create_user(admin, org, dict(NEW))
    make_member(user, other, default=False)
    assert len(MockKeycloakAdmin.accounts) == 1
    assert Employee.objects.count() == 0
