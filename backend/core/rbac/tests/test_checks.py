import pytest
from django.core import checks
from django.test import override_settings

from core.rbac.checks import check_api_permissions


def ids(messages):
    return sorted((m.id, m.msg.split()[0]) for m in messages)


@override_settings(ROOT_URLCONF="core.rbac.tests.urls_unprotected")
def test_the_check_fails_for_a_view_without_a_permission():
    messages = check_api_permissions()
    assert ids(messages) == [("rbac.E001", "/api/v1/forgotten/"), ("rbac.E002", "/api/v1/nocode/")]
    assert all(isinstance(m, checks.Error) for m in messages)


@override_settings(ROOT_URLCONF="core.rbac.tests.urls_protected")
def test_the_check_passes_when_every_view_declares_one():
    assert check_api_permissions() == []


def test_the_real_project_passes_the_check_and_it_runs_with_manage_check():
    assert check_api_permissions() == []
    assert check_api_permissions in checks.registry.registry.registered_checks


@pytest.mark.parametrize("prefix", ["api/health/live", "api/schema/"])
def test_public_routes_are_the_only_allow_listed_ones(prefix):
    from core.rbac.checks import PUBLIC_ROUTES

    assert prefix in PUBLIC_ROUTES and len(PUBLIC_ROUTES) == 4
