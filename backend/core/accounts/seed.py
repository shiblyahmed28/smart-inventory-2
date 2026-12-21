"""Demo users in Keycloak (docs/MANUALS.md "Demo credentials"). Passwords are demo-only and live in Keycloak, not here.

The local `accounts_user` rows are created here too (with the real Keycloak id), so membership, role and employee
seeders can point at them; first sign-in then finds the row (D-029 still covers every other user: just-in-time).
"""

from __future__ import annotations

import os
from typing import cast

from django.conf import settings
from django.core.management.base import CommandError

from core.common.adapters import registry
from core.common.seeding import SeedContext, SeedResult, seeder

from .adapters.keycloak_admin import KeycloakAdminAdapter, KeycloakUserSpec

# Same list as docs/MANUALS.md. (username, role label)
DEMO_USERS = (
    ("superadmin", "Super Admin"),
    ("orgadmin", "Organization Admin"),
    ("nazrul", "Store In-Charge"),
    ("abul", "Store Keeper"),
    ("moinal", "Store Keeper"),
    ("hossain", "Store Keeper"),
    ("kamrul", "Store Keeper"),
    ("sumi", "Supervisor"),
    ("rahima", "Requisitioner"),
    ("mgmt", "Management"),
    ("guard", "Gate Guard"),
    ("demo2admin", "Second Org Admin"),
)

# Demo-only credential published in docs/MANUALS.md. On a server that is not in development mode (DEBUG off) the
# password must come from SEED_DEMO_PASSWORD so a public demo never ships with the published one by accident.
_DEV_DEMO_PASSWORD = "Demo@12345"  # noqa: S105


def demo_password() -> str:
    from_env = os.environ.get("SEED_DEMO_PASSWORD", "")
    if from_env:
        return from_env
    if settings.DEBUG:
        return _DEV_DEMO_PASSWORD
    raise CommandError("DEBUG is off: set SEED_DEMO_PASSWORD in .env to choose the password of the demo users.")


def _adapter() -> KeycloakAdminAdapter:
    return cast(KeycloakAdminAdapter, registry.get("keycloak_admin"))


def _spec(username: str, role: str, password: str) -> KeycloakUserSpec:
    return KeycloakUserSpec(
        username=username,
        email=f"{username}@demo.invalid",
        first_name=username.title(),
        last_name=role,
        password=password,
    )


# No reset: the demo users are identities, and deleting them in Keycloak would give them new ids, so the local rows
# created at their first sign-in (D-029) would no longer match and they could not sign in again. `--reset` therefore
# leaves them alone; `make down v=-v` starts from nothing. Note (1.1 done): reset clears the seeded business data.
@seeder("accounts", order=10)
def seed_users(ctx: SeedContext) -> SeedResult:
    adapter = _adapter()
    password = demo_password()
    created = sum(1 for username, role in DEMO_USERS if adapter.ensure_user(_spec(username, role, password)))
    for username, _role in DEMO_USERS:
        _ensure_local_user(adapter, username)
    return SeedResult(created=created, existing=len(DEMO_USERS) - created)


def _ensure_local_user(adapter: KeycloakAdminAdapter, username: str) -> None:
    """The local row with the real Keycloak id, so the roles and memberships of the other seeders can point at it and
    the first sign-in finds it (`provision_user` looks up by `sub`). If Keycloak was recreated, the id is refreshed."""
    from .models import User, UserPreferences, UserProfile

    sub = adapter.find_user_id(username)
    if sub is None:
        return
    user = User.objects.filter(username=username).first()
    if user is None:
        user = User.objects.create(
            keycloak_sub=sub,
            username=username,
            email=f"{username}@demo.invalid",
            display_name=username.title(),
            is_super_admin=username == "superadmin",
        )
    elif user.keycloak_sub != sub:
        user.keycloak_sub = sub
        user.save(update_fields=["keycloak_sub"])
    UserProfile.objects.get_or_create(user=user)
    UserPreferences.objects.get_or_create(user=user)


# ---------------------------------------------------------------- employees
RECEIVERS = (
    ("Md. Rafiqul Islam", "মোঃ রফিকুল ইসলাম", "Assistant Engineer"),
    ("Shahana Parvin", "শাহানা পারভীন", "Senior Officer"),
    ("Abdur Rahman", "আব্দুর রহমান", "Technician"),
    ("Nasrin Akter", "নাসরীন আক্তার", "Accounts Officer"),
    ("Kamal Uddin", "কামাল উদ্দিন", "Driver"),
    ("Farhana Yesmin", "ফারহানা ইয়াসমিন", "Office Assistant"),
    ("Jahangir Alam", "জাহাঙ্গীর আলম", "Foreman"),
    ("Sultana Razia", "সুলতানা রাজিয়া", "Data Entry Operator"),
    ("Mizanur Rahman", "মিজানুর রহমান", "Electrician"),
    ("Taslima Begum", "তাসলিমা বেগম", "Junior Officer"),
    ("Anwar Hossain", "আনোয়ার হোসেন", "Mechanic"),
    ("Rokeya Khatun", "রোকেয়া খাতুন", "Cleaner"),
    ("Shafiqul Karim", "শফিকুল করিম", "Assistant Manager"),
    ("Moushumi Das", "মৌসুমী দাস", "Programmer"),
    ("Delwar Hossain", "দেলোয়ার হোসেন", "Security Guard"),
    ("Salma Khanam", "সালমা খানম", "Store Assistant"),
    ("Habibur Rahman", "হাবিবুর রহমান", "Surveyor"),
    ("Lutfun Nahar", "লুৎফুন নাহার", "Nurse"),
    ("Imran Hasan", "ইমরান হাসান", "Network Engineer"),
    ("Pushpita Roy", "পুষ্পিতা রায়", "Research Officer"),
)
DEMO_BN = {
    "superadmin": "সুপার অ্যাডমিন",
    "orgadmin": "প্রতিষ্ঠান অ্যাডমিন",
    "nazrul": "নজরুল ইসলাম",
    "abul": "আবুল কালাম",
    "moinal": "মইনাল হোসেন",
    "hossain": "হোসেন আহমেদ",
    "kamrul": "কামরুল হাসান",
    "sumi": "সুমি আক্তার",
    "rahima": "রহিমা খাতুন",
    "mgmt": "ব্যবস্থাপনা কর্মকর্তা",
    "guard": "গেট গার্ড",
    "demo2admin": "দ্বিতীয় প্রতিষ্ঠান অ্যাডমিন",
}
DEMO_UNIT = {"orgadmin": "HO", "nazrul": "ACC", "abul": "ACC", "moinal": "ACC", "hossain": "ACC", "kamrul": "ACC",
             "sumi": "ICT", "rahima": "ICT", "mgmt": "HO", "guard": "CTG"}  # fmt: skip


@seeder("employees", order=30)
def seed_employees(ctx: SeedContext) -> SeedResult:
    """One employee per demo user (superadmin excluded: not an employee) plus 20 receivers without logins.

    The local user rows exist (the accounts seeder creates them), so `employee.user` is linked; a user created
    later is linked the next time the seeder runs (it is idempotent).
    """
    from core.organizations.models import Organization, OrgUnit

    from .models import Employee, User, UserProfile

    created = existing = 0

    def ensure(
        organization: Organization,
        number: str,
        name_en: str,
        name_bn: str,
        designation: str,
        unit_code: str | None,
        email: str = "",
    ) -> None:
        nonlocal created, existing
        unit = OrgUnit.objects.for_org(organization).filter(code=unit_code).first() if unit_code else None
        employee, was_created = Employee.objects.get_or_create(
            organization=organization,
            employee_no=number,
            defaults={
                "name_en": name_en,
                "name_bn": name_bn,
                "designation": designation,
                "org_unit": unit,
                "email": email,
            },
        )
        created, existing = created + was_created, existing + (not was_created)
        username = email.partition("@")[0]
        user = User.objects.filter(username=username).first() if username else None
        if user is not None:
            if employee.user_id is None:
                employee.user = user
                employee.save()
            profile = UserProfile.objects.filter(user=user, org_unit__isnull=True).first()
            if profile is not None and unit is not None:  # a user sits in the unit of their employee record
                profile.org_unit = unit
                profile.designation = profile.designation or designation
                profile.save()

    spectrum = Organization.objects.filter(code="SPECTRUM-DEMO").first()
    demo2 = Organization.objects.filter(code="DEMO-2").first()
    if spectrum is None or demo2 is None:
        raise CommandError("The organizations seeder must run first (it does, by order); is it missing?")
    for number, (username, role) in enumerate(DEMO_USERS, start=1):
        if username == "superadmin":
            continue
        organization = demo2 if username == "demo2admin" else spectrum
        ensure(
            organization,
            f"EMP-{number:04d}",
            username.title(),
            DEMO_BN[username],
            role,
            "HO" if username == "demo2admin" else DEMO_UNIT.get(username),
            email=f"{username}@demo.invalid",
        )
    for index, (name_en, name_bn, designation) in enumerate(RECEIVERS, start=101):
        ensure(spectrum, f"EMP-{index:04d}", name_en, name_bn, designation, ("ACC", "ICT", "CTG", "HO")[index % 4])
    return SeedResult(created=created, existing=existing)
