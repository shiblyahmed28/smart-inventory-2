from io import StringIO

import pytest
from django.core.management import call_command

from core.accounts.models import Employee, User
from core.organizations.models import Organization

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "Test-only-9x!")


def seed():
    out = StringIO()
    call_command("seed_demo", stdout=out)
    return out.getvalue()


def test_demo_employees_and_twenty_receivers():
    seed()
    spectrum = Organization.objects.get(code="SPECTRUM-DEMO")
    assert Employee.objects.for_org(spectrum).count() == 10 + 20  # 10 demo users (not superadmin, not demo2admin) + 20
    assert Employee.objects.for_org(Organization.objects.get(code="DEMO-2")).count() == 1
    receivers = Employee.objects.for_org(spectrum).filter(email="")
    assert receivers.count() == 20 and all(e.user_id is None and e.name_bn for e in receivers)
    assert Employee.objects.get(email="abul@demo.invalid").org_unit_id is not None


def test_demo_users_are_linked_on_the_first_run_and_a_later_user_on_the_next(user_factory):
    seed()
    abul = User.objects.get(username="abul")  # the accounts seeder created the local row with the Keycloak id
    assert Employee.objects.get(email="abul@demo.invalid").user_id == abul.pk
    before = Employee.objects.count()
    seed()
    assert Employee.objects.count() == before
    assert User.objects.filter(username="abul").count() == 1


# BUG-003: a database seeded before profiles got their unit stayed without one on every later `make seed`.
def test_a_user_profile_gets_the_unit_of_their_employee_record_on_a_later_run():
    from core.accounts.models import UserProfile

    seed()
    nazrul = User.objects.get(username="nazrul")
    assert UserProfile.objects.get(user=nazrul).org_unit_id is not None
    UserProfile.objects.filter(user=nazrul).update(org_unit=None)  # as in a database seeded by an older version
    seed()
    employee = Employee.objects.get(email="nazrul@demo.invalid")
    assert UserProfile.objects.get(user=nazrul).org_unit_id == employee.org_unit_id
