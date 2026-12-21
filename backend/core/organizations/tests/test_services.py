from datetime import date

import pytest
from django.db import IntegrityError, transaction

from core.common.exceptions import ConflictError, ValidationFailed
from core.organizations import services
from core.organizations.models import OrganizationMembership, OrgUnit
from core.organizations.tests.factories import make_member, make_org

pytestmark = pytest.mark.django_db


# ---- fiscal years -----------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("day", "code", "start", "end"),
    [
        (date(2026, 6, 30), "2025-26", date(2025, 7, 1), date(2026, 6, 30)),
        (date(2026, 7, 1), "2026-27", date(2026, 7, 1), date(2027, 6, 30)),
        (date(2026, 1, 15), "2025-26", date(2025, 7, 1), date(2026, 6, 30)),
        (date(2099, 12, 31), "2099-00", date(2099, 7, 1), date(2100, 6, 30)),
    ],
)
def test_fiscal_year_for_july_start(day, code, start, end):
    span = services.fiscal_year_for(day, make_org())
    assert (span.code, span.start_date, span.end_date) == (code, start, end)


def test_fiscal_year_for_follows_the_organizations_start_month():
    january = make_org("CAL", fiscal_year_start_month=1)
    span = services.fiscal_year_for(date(2026, 12, 31), january)
    assert (span.code, span.start_date, span.end_date) == ("2026", date(2026, 1, 1), date(2026, 12, 31))
    april = make_org("APR", fiscal_year_start_month=4)
    assert services.fiscal_year_for(date(2026, 3, 31), april).code == "2025-26"
    assert services.fiscal_year_for(date(2026, 4, 1), april).code == "2026-27"


def test_get_or_create_fiscal_year_is_idempotent():
    org = make_org()
    first = services.get_or_create_fiscal_year(None, org, date(2026, 6, 30))
    second = services.get_or_create_fiscal_year(None, org, date(2025, 8, 1))
    assert first.pk == second.pk and first.code == "2025-26"


def test_overlapping_or_inverted_fiscal_years_are_refused(user_factory):
    org, actor = make_org(), user_factory()
    services.create_fiscal_year(
        actor, org, {"code": "2026-27", "start_date": date(2026, 7, 1), "end_date": date(2027, 6, 30)}
    )
    with pytest.raises(ConflictError):
        services.create_fiscal_year(
            actor, org, {"code": "X", "start_date": date(2027, 6, 1), "end_date": date(2027, 12, 31)}
        )
    with pytest.raises(ValidationFailed):
        services.create_fiscal_year(
            actor, org, {"code": "Y", "start_date": date(2030, 1, 2), "end_date": date(2030, 1, 1)}
        )


# ---- organizations ------------------------------------------------------------------------------------------
def test_brand_colour_needs_contrast_4_5_on_white(user_factory):
    actor = user_factory()
    with pytest.raises(ValidationFailed) as low:
        services.create_organization(actor, {"code": "LOW", "name_en": "Low", "brand_color": "#FFEB3B"})
    assert low.value.details[0]["field"] == "brand_color" and low.value.details[0]["code"] == "low_contrast"
    with pytest.raises(ValidationFailed):
        services.create_organization(actor, {"code": "BAD", "name_en": "Bad", "brand_color": "blue"})
    ok = services.create_organization(actor, {"code": "ok", "name_en": "Ok", "brand_color": "#1f4e79"})
    assert (ok.code, ok.brand_color) == ("OK", "#1F4E79")  # normalised
    assert make_org("PLAIN").brand_color == ""  # a brand colour is optional


def test_unknown_timezone_and_duplicate_code_are_refused(user_factory):
    actor = user_factory()
    with pytest.raises(ValidationFailed):
        services.create_organization(actor, {"code": "TZ", "name_en": "x", "timezone": "Mars/Base"})
    services.create_organization(actor, {"code": "DUP", "name_en": "x"})
    with pytest.raises(ValidationFailed):
        services.create_organization(actor, {"code": "dup", "name_en": "y"})


def test_update_validates_the_brand_colour_too(user_factory):
    org = make_org()
    with pytest.raises(ValidationFailed):
        services.update_organization(user_factory(), org, {"brand_color": "#EEEEEE"})


def test_organizations_are_deactivated_not_deleted(user_factory):
    org = make_org()
    services.set_organization_active(user_factory(), org, False)
    org.refresh_from_db()
    assert org.is_active is False and org.deactivated_at is not None
    services.set_organization_active(user_factory(), org, True)
    org.refresh_from_db()
    assert org.is_active is True and org.deactivated_at is None


# ---- org units ----------------------------------------------------------------------------------------------
def unit(org, code, parent=None, actor=None):
    return services.create_org_unit(
        actor, org, {"code": code, "name_en": code, "parent": parent.pk if parent else None}
    )


def test_unit_tree_and_moves(user_factory):
    org, actor = make_org(), user_factory()
    root, child, grandchild = unit(org, "R"), None, None
    child = unit(org, "C", root)
    grandchild = unit(org, "G", child)
    sibling = unit(org, "S", root)
    services.move_org_unit(actor, grandchild, sibling.pk)
    grandchild.refresh_from_db()
    assert grandchild.parent_id == sibling.pk
    services.move_org_unit(actor, grandchild, None)
    grandchild.refresh_from_db()
    assert grandchild.parent_id is None


@pytest.mark.parametrize("target", ["self", "child", "grandchild"])
def test_a_unit_cannot_be_moved_under_itself_or_a_descendant(user_factory, target):
    org, actor = make_org(), user_factory()
    root = unit(org, "R")
    child = unit(org, "C", root)
    grandchild = unit(org, "G", child)
    new_parent = {"self": root, "child": child, "grandchild": grandchild}[target]
    with pytest.raises(ValidationFailed) as error:
        services.move_org_unit(actor, root, new_parent.pk)
    assert error.value.details[0]["code"] == "cycle"
    root.refresh_from_db()
    assert root.parent_id is None  # nothing changed


def test_unit_codes_are_unique_per_organization_only(user_factory):
    a, b = make_org("A1"), make_org("B1")
    unit(a, "HO")
    unit(b, "HO")  # same code in another organization is fine
    with pytest.raises(ValidationFailed):
        unit(a, "ho")


def test_a_unit_with_active_children_cannot_be_deactivated(user_factory):
    org, actor = make_org(), user_factory()
    root = unit(org, "R")
    child = unit(org, "C", root)
    with pytest.raises(ConflictError):
        services.set_org_unit_active(actor, root, False)
    services.set_org_unit_active(actor, child, False)
    services.set_org_unit_active(actor, root, False)
    assert OrgUnit.objects.filter(pk=root.pk, is_active=False).exists()


# ---- memberships ----------------------------------------------------------------------------------------------
def test_the_first_membership_becomes_the_default_and_there_is_only_one(user_factory):
    user, actor = user_factory(), user_factory(is_super_admin=True)  # B2: super admin only
    a, b = make_org("MA"), make_org("MB")
    first = services.add_membership(actor, a, user.pk, None)
    second = services.add_membership(actor, b, user.pk, None)
    assert first.is_default and not second.is_default
    services.set_default_membership(actor, second)
    first.refresh_from_db()
    assert second.is_default and not first.is_default
    assert OrganizationMembership.objects.filter(user=user, is_default=True).count() == 1


def test_database_refuses_two_default_memberships_for_one_user(user_factory):
    user = user_factory()
    make_member(user, make_org("DA"))
    with pytest.raises(IntegrityError), transaction.atomic():
        OrganizationMembership.objects.create(user=user, organization=make_org("DB"), is_default=True)


def test_deactivating_the_default_membership_promotes_another(user_factory):
    user, actor = user_factory(), user_factory(is_super_admin=True)  # B2: super admin only
    a, b = make_org("PA"), make_org("PB")
    first = services.add_membership(actor, a, user.pk, None)
    second = services.add_membership(actor, b, user.pk, None)
    services.deactivate_membership(actor, first)
    first.refresh_from_db()
    second.refresh_from_db()
    assert not first.is_active and not first.is_default and second.is_default


def test_adding_an_existing_member_conflicts_and_a_former_member_is_reactivated(user_factory):
    user, actor, org = user_factory(), user_factory(), make_org()
    membership = services.add_membership(actor, org, user.pk, None)
    with pytest.raises(ConflictError):
        services.add_membership(actor, org, user.pk, None)
    services.deactivate_membership(actor, membership)
    again = services.add_membership(actor, org, user.pk, None)
    assert again.pk == membership.pk and again.is_active and again.is_default


def test_unknown_or_inactive_user_cannot_be_added(user_factory):
    import uuid

    org, actor = make_org(), user_factory()
    with pytest.raises(ValidationFailed):
        services.add_membership(actor, org, uuid.uuid4(), None)
    gone = user_factory(is_active=False)
    with pytest.raises(ValidationFailed):
        services.add_membership(actor, org, gone.pk, None)
