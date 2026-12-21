"""Reads for the accounts module."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from typing import Any

from django.db.models import Prefetch, QuerySet

from core.organizations.models import Organization
from core.organizations.selectors import me_organizations

from .models import Employee, User, UserPreferences, UserProfile


def get_user_by_sub(sub: str) -> User | None:
    return User.objects.filter(keycloak_sub=sub).first()


def user_ids_by_sub(subs: Collection[str]) -> dict[str, Any]:
    """Keycloak id (token `sub`) -> local user id, for the ones that exist here."""
    return dict(User.objects.filter(keycloak_sub__in=subs).values_list("keycloak_sub", "id"))


def me_payload(user: User) -> dict[str, Any]:
    """The `/me/` response (the view adds the effective permissions of the active organization)."""
    return {
        "id": user.pk,
        "username": user.username,
        "email": user.email,
        "display_name": user.display_name,
        "is_active": user.is_active,
        "is_super_admin": user.is_super_admin,
        "last_login_at": user.last_login_at,
        "profile": profile_payload(user),
        "preferences": preferences_payload(get_preferences(user)),
        "organizations": me_organizations(user),
        "permissions": [],
    }


def users_of(organization: Organization) -> QuerySet[User]:
    """Users with an active membership of the organization (invariant 11: users are reached through membership)."""
    return (
        User.objects.filter(memberships__organization=organization, memberships__is_active=True)
        .select_related("profile")
        .prefetch_related(
            Prefetch(
                "employees",
                queryset=Employee.objects.filter(organization=organization),
                to_attr="org_employees",
            )
        )
        .distinct()
    )


def employees_of(organization: Organization) -> QuerySet[Employee]:
    return Employee.objects.for_org(organization).select_related("org_unit", "user")


def get_profile(user: User) -> UserProfile:
    """The user's profile, or an unsaved empty one (just-in-time users have none until they or an admin set it)."""
    return getattr(user, "profile", None) or UserProfile(user=user)


def profile_payload(user: User) -> dict[str, Any]:
    profile = get_profile(user)
    return {
        "designation": profile.designation,
        "phone": profile.phone,
        "photo_path": profile.photo_path,
        "org_unit": profile.org_unit_id,
    }


def get_preferences(user: User) -> UserPreferences:
    """The user's preferences, or the defaults (not saved until the first PATCH)."""
    return getattr(user, "preferences", None) or UserPreferences(user=user)


def preferences_payload(preferences: UserPreferences) -> dict[str, Any]:
    return {
        "language": preferences.language,
        "theme": preferences.theme,
        "primary_color": preferences.primary_color,
        "background_color": preferences.background_color,
        "text_color": preferences.text_color,
        "density": preferences.density,
        "saved_filters": preferences.saved_filters,
        "dashboard_layout_id": preferences.dashboard_layout_id,
    }


def user_by_id(user_id: uuid.UUID) -> User | None:
    return User.objects.filter(pk=user_id).first()


def active_users(user_ids: Collection[uuid.UUID]) -> QuerySet[User]:
    return User.objects.filter(pk__in=user_ids, is_active=True)


def unit_id_of(user: User) -> uuid.UUID | None:
    """The organization unit of the person's profile, or None."""
    unit_id: uuid.UUID | None = UserProfile.objects.filter(user=user).values_list("org_unit_id", flat=True).first()
    return unit_id


def languages_of(user_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The interface language each person chose; people who never saved preferences are absent."""
    return dict(UserPreferences.objects.filter(user_id__in=user_ids).values_list("user_id", "language"))
