"""Writes for the accounts module: just-in-time provisioning, user administration through the Keycloak admin adapter,
employees and preferences.

Audit: every write calls `core.audit` in the same transaction as the change, and publishes a domain event
(`accounts.*`) after commit.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import timedelta
from typing import Any, cast

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.audit import services as audit
from core.common import events
from core.common.adapters import registry
from core.common.colors import contrast_ratio, normalize_hex
from core.common.exceptions import (
    ApiError,
    ConflictError,
    PermissionDeniedError,
    ServiceUnavailable,
    ValidationFailed,
)
from core.organizations import selectors as org_selectors
from core.organizations import services as org_services
from core.organizations.models import Organization

from . import selectors
from .adapters.keycloak_admin import KeycloakAdminAdapter, KeycloakAdminError, KeycloakNewUser
from .models import Employee, User, UserPreferences, UserProfile

logger = logging.getLogger(__name__)

LAST_LOGIN_REFRESH = timedelta(minutes=5)
IDENTITY_FIELDS = ("username", "email", "display_name")


class ProvisioningError(ApiError):
    status_code = 401
    code = "not_authenticated"
    default_message = "This account cannot be provisioned."


def _profile_from_claims(claims: Mapping[str, Any]) -> dict[str, str]:
    sub = str(claims["sub"])
    return {
        "username": str(claims.get("preferred_username") or sub)[:150],
        "email": str(claims.get("email") or "")[:254],
        "display_name": str(claims.get("name") or claims.get("preferred_username") or "")[:200],
    }


def provision_user(claims: Mapping[str, Any]) -> User:
    """Return the local user for `claims["sub"]`, creating it on the first request.

    Exactly one row per `sub` even under concurrency: the unique constraint decides and the loser re-reads.
    Profile fields follow Keycloak; `is_active` and `is_super_admin` never come from a token.
    """
    sub = str(claims["sub"])
    profile = _profile_from_claims(claims)
    now = timezone.now()

    user = User.objects.filter(keycloak_sub=sub).first()
    if user is None:
        try:
            with transaction.atomic():
                user = User.objects.create(keycloak_sub=sub, last_login_at=now, **profile)
                audit.record(None, "accounts.user.provisioned", user, audit.diff({}, profile))
            return user
        except IntegrityError:
            user = User.objects.filter(keycloak_sub=sub).first()
            if user is None:  # the sub is new but the username belongs to another identity
                logger.warning(
                    "username already used by another Keycloak identity", extra={"username": profile["username"]}
                )
                raise ProvisioningError() from None

    if not user.is_active:
        return user  # authentication rejects it; a deactivated account is not touched by sign-in attempts

    changed = [name for name, value in profile.items() if getattr(user, name) != value]
    stale = user.last_login_at is None or now - user.last_login_at > LAST_LOGIN_REFRESH
    if changed or stale:
        before = audit.snapshot(user, changed)
        for name in changed:
            setattr(user, name, profile[name])
        user.last_login_at = now if stale else user.last_login_at
        try:
            with transaction.atomic():
                user.save(update_fields=[*changed, "last_login_at"])
                if changed:
                    audit.record(None, "accounts.user.synced", user, audit.diff(before, audit.snapshot(user, changed)))
        except IntegrityError:  # renamed to a username another user holds: keep the old one, do not fail the request
            logger.warning("profile update skipped (username conflict)", extra={"user_id": str(user.pk)})
            user.refresh_from_db()
    return user


# ---------------------------------------------------------------- helpers
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
MIN_TEXT_CONTRAST = 4.5


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def keycloak() -> KeycloakAdminAdapter:
    return cast(KeycloakAdminAdapter, registry.get("keycloak_admin"))


@contextmanager
def keycloak_errors() -> Iterator[None]:
    """Turn an adapter failure into an API error: 409 for "already exists", 503 for everything else."""
    try:
        yield
    except KeycloakAdminError as exc:
        logger.warning("keycloak admin call failed: %s", exc)  # the message never carries a secret
        if exc.status == 409:
            raise ConflictError(
                "The identity provider already has a user with this username or e-mail.",
                message_bn="পরিচয় সেবায় এই ইউজারনেম বা ইমেইলে ইতিমধ্যে একজন ব্যবহারকারী আছে।",
                code="identity_conflict",
            ) from None
        raise ServiceUnavailable(
            "The identity provider could not complete the request. Nothing was changed.",
            message_bn="পরিচয় সেবা অনুরোধটি সম্পন্ন করতে পারেনি। কিছুই পরিবর্তন হয়নি।",
        ) from None


def split_name(display_name: str) -> tuple[str, str]:
    """Keycloak keeps first and last name; `name` in the token is "first last", so the join round-trips."""
    first, _, last = display_name.strip().rpartition(" ")
    return (first, last) if first else (last, "")


def _check_email(value: str, *, required: bool) -> str:
    value = value.strip().lower()
    if not value:
        if required:
            raise _invalid("email", "E-mail is required.", "ইমেইল আবশ্যক।", "required")
        return ""
    try:
        validate_email(value)
    except DjangoValidationError:
        raise _invalid("email", "Enter a valid e-mail address.", "সঠিক ইমেইল ঠিকানা দিন।") from None
    return value


def _unit(organization: Organization, unit_id: uuid.UUID | None, field: str = "org_unit") -> Any:
    if unit_id is None:
        return None
    unit = org_selectors.org_units(organization).filter(pk=unit_id, is_active=True).first()
    if unit is None:  # another organization's unit is simply not found
        raise _invalid(field, "Organization unit not found.", "সাংগঠনিক ইউনিট পাওয়া যায়নি।", "not_found")
    return unit


def _event(name: str, actor: User | None, **payload: Any) -> None:
    events.publish(name, actor_id=getattr(actor, "pk", None), **payload)


def _user_state(user: User, organization: Organization | None) -> dict[str, Any]:
    """What an audit entry about a person compares: identity, profile and (in an organization) the employee link."""
    profile = UserProfile.objects.filter(user=user).first() or UserProfile(user=user)
    state = {
        **audit.snapshot(user, (*IDENTITY_FIELDS, "is_active")),
        **audit.snapshot(profile, (*PROFILE_FIELDS, "org_unit")),
    }
    if organization is not None:
        employee = Employee.objects.for_org(organization).filter(user=user).first()
        state["employee"] = employee.pk if employee else None
    return state


def _audit_user(
    actor: User | None, action: str, user: User, organization: Organization | None, changes: Mapping[str, Any]
) -> None:
    unit_id = UserProfile.objects.filter(user=user).values_list("org_unit_id", flat=True).first()
    audit.record(actor, f"accounts.user.{action}", user, changes, organization=organization, org_unit_id=unit_id)


# ---------------------------------------------------------------- user administration
PROFILE_FIELDS = ("designation", "phone")


def _link_employee(actor: User, organization: Organization, user: User, employee_id: uuid.UUID | None) -> None:
    """Make `employee_id` the employee record of `user` in this organization (None: unlink)."""
    current = list(Employee.objects.for_org(organization).filter(user=user))
    if employee_id is None:
        for previous in current:
            previous.user = None
            previous.updated_by = actor
            previous.save()
        return
    employee = Employee.objects.for_org(organization).filter(pk=employee_id, is_active=True).first()
    if employee is None:
        raise _invalid("employee", "Employee not found.", "কর্মী পাওয়া যায়নি।", "not_found")
    if employee.user_id not in (None, user.pk):
        raise _invalid(
            "employee", "This employee is already linked to another user.", "এই কর্মী ইতিমধ্যে অন্য ব্যবহারকারীর সঙ্গে যুক্ত।",
            "already_linked",
        )  # fmt: skip
    for other in current:
        if other.pk != employee.pk:
            other.user = None
            other.save()
    employee.user = user
    employee.updated_by = actor
    employee.save()


def create_user(actor: User, organization: Organization, data: dict[str, Any]) -> tuple[User, bool]:
    """Create the identity in Keycloak first, then the local rows; if the local part fails, remove the Keycloak user.

    Returns (user, invite_sent). The person sets their own password through the e-mailed Keycloak link
    (`UPDATE_PASSWORD`); a failure to send it does not undo the account (an admin can send it again).
    """
    username = str(data.get("username", "")).strip().lower()
    if not USERNAME_RE.match(username):
        raise _invalid(
            "username",
            "Username must be 3-64 characters: lower-case letters, digits, '.', '_' or '-'.",
            "ইউজারনেম ৩-৬৪ অক্ষরের হতে হবে: ছোট হাতের অক্ষর, সংখ্যা, '.', '_' বা '-'।",
        )
    email = _check_email(str(data.get("email", "")), required=True)
    display_name = str(data.get("display_name", "")).strip()
    if not display_name:
        raise _invalid("display_name", "Name is required.", "নাম আবশ্যক।", "required")
    if User.objects.filter(username=username).exists():
        raise _invalid("username", "This username is already used.", "এই ইউজারনেমটি ইতিমধ্যে ব্যবহৃত।", "duplicate")
    unit = _unit(organization, data.get("org_unit"))
    if (
        data.get("employee") is not None
        and not Employee.objects.for_org(organization).filter(pk=data["employee"]).exists()
    ):
        raise _invalid("employee", "Employee not found.", "কর্মী পাওয়া যায়নি।", "not_found")

    first, last = split_name(display_name)
    adapter = keycloak()
    with keycloak_errors():
        keycloak_id = adapter.create_user(KeycloakNewUser(username, email, first, last))
    try:
        with transaction.atomic():
            user = User.objects.create(
                keycloak_sub=keycloak_id,
                username=username,
                email=email,
                display_name=display_name,
                created_by=actor,
                updated_by=actor,
            )
            UserProfile.objects.create(
                user=user,
                org_unit=unit,
                created_by=actor,
                updated_by=actor,
                **{name: str(data.get(name, "")).strip() for name in PROFILE_FIELDS},
            )
            UserPreferences.objects.create(user=user, created_by=actor, updated_by=actor)
            org_services.add_membership(actor, organization, user.pk, None)
            if data.get("employee") is not None:
                _link_employee(actor, organization, user, data["employee"])
            _audit_user(actor, "created", user, organization, audit.diff({}, _user_state(user, organization)))
            _event("accounts.user.created", actor, user_id=user.pk, organization_id=organization.pk)
    except BaseException:
        _compensate(adapter, keycloak_id)
        raise
    invite_sent = True
    if data.get("send_invite", True):
        try:
            adapter.send_actions_email(keycloak_id, ["UPDATE_PASSWORD"])
        except KeycloakAdminError as exc:
            logger.warning("invitation e-mail not sent: %s", exc)
            invite_sent = False
    else:
        invite_sent = False
    return user, invite_sent


def _compensate(adapter: KeycloakAdminAdapter, keycloak_id: str) -> None:
    """The local insert failed after Keycloak accepted the user: take the Keycloak user out again."""
    try:
        adapter.delete_user_by_id(keycloak_id)
    except KeycloakAdminError:
        logger.error(
            "could not remove the Keycloak user after a failed create; remove it by hand",
            extra={"keycloak_id": keycloak_id},
        )


def unit_of(user: User) -> uuid.UUID | None:
    """The organization unit of the person's profile (None when they have no profile or no unit)."""
    return UserProfile.objects.filter(user=user).values_list("org_unit_id", flat=True).first()


def guard_identity_write(actor: User, organization: Organization | None, user: User) -> None:
    """For other apps whose actions amount to managing a person (2.1: force logout)."""
    _guard_identity_write(actor, organization, user)


def _guard_identity_write(actor: User, organization: Organization | None, user: User) -> None:
    """Phase 1 review B2. Users are global: only a super admin writes the identity of a person who also belongs to
    another organization, and nobody rewrites a colleague who holds more than they could grant."""
    if actor.is_super_admin or actor.pk == user.pk:
        return
    if organization is None:
        raise PermissionDeniedError()
    if org_selectors.has_membership_elsewhere(user, organization):
        raise PermissionDeniedError(
            "This person also belongs to another organization: only a super admin can change them.",
            message_bn="এই ব্যক্তি অন্য প্রতিষ্ঠানেরও সদস্য: শুধু সুপার অ্যাডমিন পরিবর্তন করতে পারেন।",
            code="shared_user",
        )
    from core.rbac import services as rbac_services  # lazy: rbac imports accounts models

    rbac_services.guard_manage_user(actor, organization, user)


@transaction.atomic
def update_user(actor: User, organization: Organization, user: User, data: dict[str, Any]) -> User:
    if user.is_super_admin and not actor.is_super_admin:
        raise PermissionDeniedError()
    _guard_identity_write(actor, organization, user)
    before = _user_state(user, organization)
    changed_identity = False
    if "email" in data:
        email = _check_email(str(data["email"]), required=True)
        changed_identity |= email != user.email
        user.email = email
    if "display_name" in data:
        name = str(data["display_name"]).strip()
        if not name:
            raise _invalid("display_name", "Name is required.", "নাম আবশ্যক।", "required")
        changed_identity |= name != user.display_name
        user.display_name = name
    user.updated_by = actor
    user.save()
    profile, _ = UserProfile.objects.get_or_create(user=user, defaults={"created_by": actor})
    for name in PROFILE_FIELDS:
        if name in data:
            setattr(profile, name, str(data[name]).strip())
    if "org_unit" in data:
        profile.org_unit = _unit(organization, data["org_unit"])
    profile.updated_by = actor
    profile.save()
    if "employee" in data:
        _link_employee(actor, organization, user, data["employee"])
    if changed_identity:  # inside the transaction: if Keycloak refuses, the local edit is rolled back
        first, last = split_name(user.display_name)
        with keycloak_errors():
            keycloak().update_user(user.keycloak_sub, email=user.email, first_name=first, last_name=last)
    _audit_user(actor, "updated", user, organization, audit.diff(before, _user_state(user, organization)))
    _event("accounts.user.updated", actor, user_id=user.pk, organization_id=organization.pk)
    return user


@transaction.atomic
def deactivate_user(actor: User, user: User, *, organization: Organization | None = None) -> User:
    """Disable in Keycloak, end every session, then mark inactive locally. Users are never deleted."""
    if user.pk == actor.pk:
        raise ConflictError(
            "You cannot deactivate your own account.",
            message_bn="নিজের অ্যাকাউন্ট নিষ্ক্রিয় করা যাবে না।",
            code="cannot_deactivate_self",
        )
    if user.is_super_admin and not actor.is_super_admin:
        raise PermissionDeniedError()
    _guard_identity_write(actor, organization, user)
    if not user.is_active:
        return user
    user.is_active = False
    user.updated_by = actor
    user.save()
    adapter = keycloak()
    with keycloak_errors():
        adapter.set_enabled(user.keycloak_sub, False)
        adapter.logout_user(user.keycloak_sub)
    _audit_user(actor, "deactivated", user, organization, audit.diff({"is_active": True}, {"is_active": False}))
    _event("accounts.user.deactivated", actor, user_id=user.pk)
    return user


@transaction.atomic
def reactivate_user(actor: User, user: User, *, organization: Organization | None = None) -> User:
    _guard_identity_write(actor, organization, user)
    if user.is_active:
        return user
    user.is_active = True
    user.updated_by = actor
    user.save()
    with keycloak_errors():
        keycloak().set_enabled(user.keycloak_sub, True)
    _audit_user(actor, "reactivated", user, organization, audit.diff({"is_active": False}, {"is_active": True}))
    _event("accounts.user.reactivated", actor, user_id=user.pk)
    return user


def send_reset_password(actor: User, user: User, *, organization: Organization | None = None) -> None:
    """Keycloak e-mails the user a link to choose a new password. An administrator never sees or sets one."""
    _guard_identity_write(actor, organization, user)
    if not user.is_active:
        raise ConflictError("The user is deactivated.", message_bn="ব্যবহারকারী নিষ্ক্রিয়।", code="user_inactive")
    if not user.email:
        raise _invalid("email", "The user has no e-mail address.", "ব্যবহারকারীর ইমেইল ঠিকানা নেই।", "required")
    with keycloak_errors():
        keycloak().send_actions_email(user.keycloak_sub, ["UPDATE_PASSWORD"])
    _audit_user(actor, "password_reset_sent", user, organization, {})
    organization_id = organization.pk if organization else None
    _event("accounts.user.password_reset_sent", actor, user_id=user.pk, organization_id=organization_id)


def create_super_admin(username: str, email: str, display_name: str, temporary_password: str) -> User:
    """Bootstrap (management command): Keycloak user with a temporary password, local row, `is_super_admin`.

    No organization membership: a super admin names the organization in `X-Organization-Id`.
    """
    username = username.strip().lower()
    if not USERNAME_RE.match(username):
        raise _invalid("username", "Invalid username.", "ইউজারনেম সঠিক নয়।")
    email = _check_email(email, required=True)
    if User.objects.filter(username=username).exists():
        raise _invalid("username", "This username is already used.", "এই ইউজারনেমটি ইতিমধ্যে ব্যবহৃত।", "duplicate")
    first, last = split_name(display_name or username)
    adapter = keycloak()
    with keycloak_errors():
        keycloak_id = adapter.create_user(
            KeycloakNewUser(username, email, first, last, temporary_password=temporary_password)
        )
    try:
        with transaction.atomic():
            user = User.objects.create(
                keycloak_sub=keycloak_id,
                username=username,
                email=email,
                display_name=display_name or username,
                is_super_admin=True,
            )
            UserProfile.objects.create(user=user)
            UserPreferences.objects.create(user=user)
            _audit_user(
                None, "created", user, None, audit.diff({}, {**_user_state(user, None), "is_super_admin": True})
            )
    except BaseException:
        _compensate(adapter, keycloak_id)
        raise
    events.publish("accounts.user.created", actor_id=None, user_id=user.pk, organization_id=None)
    return user


# ---------------------------------------------------------------- employees
EMPLOYEE_FIELDS = ("name_en", "name_bn", "designation", "phone")
EMPLOYEE_AUDITED = ("employee_no", *EMPLOYEE_FIELDS, "email", "org_unit", "user", "is_active")


def _employee_common(actor: User, organization: Organization, employee: Employee, data: dict[str, Any]) -> None:
    if "email" in data:
        employee.email = _check_email(str(data["email"]), required=False)
    for name in EMPLOYEE_FIELDS:
        if name in data:
            setattr(employee, name, str(data[name]).strip())
    if "org_unit" in data:
        employee.org_unit = _unit(organization, data["org_unit"])
    if "user" in data:
        user_id = data["user"]
        if user_id is None:
            employee.user = None
        else:
            member = selectors.users_of(organization).filter(pk=user_id).first()
            if member is None:
                raise _invalid("user", "User not found.", "ব্যবহারকারী পাওয়া যায়নি।", "not_found")
            if Employee.objects.for_org(organization).filter(user=member).exclude(pk=employee.pk).exists():
                raise _invalid(
                    "user",
                    "This user is already linked to another employee.",
                    "এই ব্যবহারকারী ইতিমধ্যে অন্য কর্মীর সঙ্গে যুক্ত।",
                    "already_linked",
                )
            employee.user = member
    if not employee.name_en.strip():
        raise _invalid("name_en", "Name is required.", "নাম আবশ্যক।", "required")
    employee.updated_by = actor


@transaction.atomic
def create_employee(actor: User, organization: Organization, data: dict[str, Any]) -> Employee:
    employee_no = str(data.get("employee_no", "")).strip().upper()
    if not employee_no:
        raise _invalid("employee_no", "Employee number is required.", "কর্মী নম্বর আবশ্যক।", "required")
    if Employee.objects.for_org(organization).filter(employee_no=employee_no).exists():
        raise _invalid(
            "employee_no", "This employee number is already used.", "এই কর্মী নম্বরটি ইতিমধ্যে ব্যবহৃত।", "duplicate"
        )
    employee = Employee(organization=organization, employee_no=employee_no, created_by=actor)
    _employee_common(actor, organization, employee, data)
    employee.save()
    changes = audit.diff({}, audit.snapshot(employee, EMPLOYEE_AUDITED))
    audit.record(actor, "accounts.employee.created", employee, changes, org_unit_id=employee.org_unit_id)
    _event("accounts.employee.created", actor, employee_id=employee.pk, organization_id=organization.pk)
    return employee


@transaction.atomic
def update_employee(actor: User, organization: Organization, employee: Employee, data: dict[str, Any]) -> Employee:
    before = audit.snapshot(employee, EMPLOYEE_AUDITED)
    _employee_common(actor, organization, employee, data)
    employee.save()
    changes = audit.diff(before, audit.snapshot(employee, EMPLOYEE_AUDITED))
    audit.record(actor, "accounts.employee.updated", employee, changes, org_unit_id=employee.org_unit_id)
    _event("accounts.employee.updated", actor, employee_id=employee.pk, organization_id=organization.pk)
    return employee


@transaction.atomic
def set_employee_active(actor: User, employee: Employee, active: bool) -> Employee:
    before = audit.snapshot(employee, ("is_active",))
    employee.updated_by = actor
    employee.deactivate(actor) if not active else employee.reactivate()
    action = "accounts.employee.activated" if active else "accounts.employee.deactivated"
    changes = audit.diff(before, audit.snapshot(employee, ("is_active",)))
    audit.record(actor, action, employee, changes, org_unit_id=employee.org_unit_id)
    _event("accounts.employee.activated" if active else "accounts.employee.deactivated", actor, employee_id=employee.pk)
    return employee


# ---------------------------------------------------------------- preferences
COLOR_FIELDS = ("primary_color", "background_color", "text_color")


@transaction.atomic
def update_preferences(user: User, data: dict[str, Any]) -> UserPreferences:
    """The caller's own preferences (any signed-in user). Colours must be hex; text on background needs 4.5:1."""
    preferences, _ = UserPreferences.objects.get_or_create(user=user, defaults={"created_by": user})
    audited = ("language", "theme", "density", "dashboard_layout_id", "saved_filters", *COLOR_FIELDS)
    before = audit.snapshot(preferences, audited)
    data = dict(data)
    for name in COLOR_FIELDS:
        if name in data:
            value = str(data[name] or "")
            normal = normalize_hex(value) if value else ""
            if value and normal is None:
                raise _invalid(name, "Use a colour like #1F4E79.", "রঙ #1F4E79 এর মতো দিন।")
            data[name] = normal or ""
    background = data.get("background_color", preferences.background_color)
    text = data.get("text_color", preferences.text_color)
    if background and text and contrast_ratio(text, background) < MIN_TEXT_CONTRAST:
        raise _invalid(
            "text_color",
            f"Text and background colours need a contrast of at least {MIN_TEXT_CONTRAST}:1 to stay readable.",
            f"লেখা ও পটভূমির রঙের কনট্রাস্ট কমপক্ষে {MIN_TEXT_CONTRAST}:1 হতে হবে।",
            "low_contrast",
        )
    for name in ("language", "theme", "density", "dashboard_layout_id", "saved_filters", *COLOR_FIELDS):
        if name in data:
            setattr(preferences, name, data[name])
    preferences.updated_by = user
    preferences.save()
    changes = audit.diff(before, audit.snapshot(preferences, audited))
    if changes["after"]:
        audit.record(user, "accounts.preferences.updated", preferences, changes)
    return preferences
