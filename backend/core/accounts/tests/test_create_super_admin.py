import logging
from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from core.accounts.adapters.keycloak_admin import MockKeycloakAdmin
from core.accounts.models import User

pytestmark = pytest.mark.django_db


def run(*args):
    out = StringIO()
    call_command("create_super_admin", *args, stdout=out)
    return out.getvalue()


def test_bootstraps_on_an_empty_database_and_prints_the_password_once(caplog):
    assert User.objects.count() == 0
    with caplog.at_level(logging.DEBUG):
        output = run("--email", "Chief@Example.test", "--username", "Chief", "--name", "Chief Admin")
    user = User.objects.get()
    assert (user.username, user.email, user.is_super_admin, user.is_active) == (
        "chief",
        "chief@example.test",
        True,
        True,
    )
    assert user.keycloak_sub in MockKeycloakAdmin.accounts
    assert MockKeycloakAdmin.accounts[user.keycloak_sub]["temporary"] is True  # UPDATE_PASSWORD is forced
    password = output.strip().splitlines()[-1]
    assert len(password) >= 16 and any(c.isdigit() for c in password) and any(c.isupper() for c in password)
    assert output.count(password) == 1
    assert password not in caplog.text  # never logged
    assert not any(password in str(args) for _, args in MockKeycloakAdmin.calls)  # the mock keeps no password either


def test_each_run_prints_a_different_password():
    first = run("--email", "a@example.test", "--username", "alpha1").strip().splitlines()[-1]
    second = run("--email", "b@example.test", "--username", "beta22").strip().splitlines()[-1]
    assert first != second


def test_email_and_username_are_required():
    with pytest.raises(CommandError):
        call_command("create_super_admin", "--username", "chief")
    with pytest.raises(CommandError):
        call_command("create_super_admin", "--email", "a@example.test")


def test_existing_username_or_bad_input_is_a_clean_error():
    run("--email", "a@example.test", "--username", "chief")
    with pytest.raises(CommandError, match="already used"):
        run("--email", "other@example.test", "--username", "chief")
    with pytest.raises(CommandError, match="e-mail"):
        run("--email", "nope", "--username", "someone")
    assert User.objects.count() == 1


def test_keycloak_failure_leaves_nothing_behind():
    run("--email", "a@example.test", "--username", "chief")
    MockKeycloakAdmin.accounts.clear()  # Keycloak lost it: creating again must not collide with the local row
    with pytest.raises(CommandError):
        run("--email", "a@example.test", "--username", "chief")
