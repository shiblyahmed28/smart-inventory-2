import pytest
from django.core.management import call_command

from core.rbac import registry, services
from core.rbac.models import Permission
from core.rbac.registry import PermissionDef, register

pytestmark = pytest.mark.django_db


def test_apps_register_their_codes_through_permissions_modules():
    codes = registry.codes()
    assert {"users.user.view", "users.session.force_logout", "rbac.role.edit", "rbac.assignment.manage"} <= codes
    assert {"orgs.organization.manage", "orgs.unit.manage"} <= codes


def test_sync_copies_the_registry_with_bilingual_names_and_sensitivity():
    row = Permission.objects.get(code="rbac.role.edit")
    assert (row.module, row.is_sensitive, row.alias, row.is_active) == ("rbac", True, "ROLE_EDIT", True)
    assert row.name_en and row.name_bn
    assert Permission.objects.count() == len(registry.codes())


def test_sync_is_idempotent_and_reports_changes():
    assert services.sync_permissions() == (0, 0, 0)
    Permission.objects.filter(code="users.user.view").update(name_en="stale")
    assert services.sync_permissions() == (0, 1, 0)
    assert Permission.objects.get(code="users.user.view").name_en == "View users"


def test_a_code_removed_from_the_code_is_deactivated_not_deleted(monkeypatch):
    monkeypatch.setattr(registry, "_registry", {k: v for k, v in registry._registry.items() if k != "users.user.view"})
    assert services.sync_permissions() == (0, 0, 1)
    row = Permission.objects.get(code="users.user.view")
    assert row.is_active is False
    monkeypatch.undo()
    assert services.sync_permissions() == (0, 1, 0)  # back again
    assert Permission.objects.get(code="users.user.view").is_active is True


def test_new_codes_are_created(monkeypatch):
    monkeypatch.setattr(registry, "_registry", dict(registry._registry))
    register("demo", PermissionDef("demo.thing.do", "Do", "করা"))
    assert services.sync_permissions()[0] == 1
    assert Permission.objects.get(code="demo.thing.do").module == "demo"


@pytest.mark.parametrize("code", ["nodots", "two.parts", "Upper.case.code", "a.b.c.d", "a.b.", "1a.b.c"])
def test_malformed_codes_are_refused(code):
    with pytest.raises(ValueError, match="must look like"):
        register("x", PermissionDef(code, "n", "ন"))


def test_a_clashing_registration_is_an_error():
    with pytest.raises(ValueError, match="already registered"):
        register("accounts", PermissionDef("users.user.view", "Other name", "অন্য"))
    register("accounts", *[d for _, d in registry.definitions() if d.code == "users.user.view"])  # same again: fine


def test_sync_permissions_command(capsys):
    call_command("sync_permissions")
    assert "permissions: 0 created, 0 updated, 0 deactivated" in capsys.readouterr().out
