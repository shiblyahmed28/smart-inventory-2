"""From a domain event to in-app notifications and e-mails: the four seeded events, wording, language, throttling."""

from __future__ import annotations

import uuid

import pytest
from django.core.cache import cache
from django.utils import timezone

from core.accounts import services as account_services
from core.accounts.models import UserPreferences
from core.audit.models import ApiSession
from core.audit.services import sessions
from core.notifications import registry, services
from core.notifications.models import Notification, NotificationDelivery, NotificationRule, NotificationTemplate
from core.organizations import services as organization_services
from core.organizations.tests.factories import make_member
from core.organizations.tests.fixtures import grant
from core.rbac import services as rbac_services
from core.rbac.models import RoleAssignment

pytestmark = pytest.mark.django_db

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0"
SEEDED = {
    "accounts.user.created",
    "accounts.user.password_reset_sent",
    "rbac.assignment.created",
    "audit.login.new_device",
}


@pytest.fixture
def organization(two_orgs):
    services.ensure_default_rules(two_orgs.a.organization)
    return two_orgs.a.organization


@pytest.fixture
def person(two_orgs, organization):
    user = two_orgs.new_user()
    make_member(user, organization)
    return user


def assignment_of(person, organization):
    role = rbac_services.create_role(None, organization, {"code": "KEEPER", "name_en": "Keeper", "name_bn": "রক্ষক"})
    return RoleAssignment.objects.create(organization=organization, user=person, role=role)


def role_event(person, organization):
    assignment = assignment_of(person, organization)
    return {"organization_id": str(organization.pk), "assignment_id": str(assignment.pk)}


def test_every_registered_event_type_has_exactly_one_rule(organization):
    registered = {t.code for t in registry.all_types()}
    assert registered >= SEEDED  # the types of phases 1 and 2; later modules add theirs (inventory.* from 5.1)
    rules = list(NotificationRule.objects.for_org(organization).values_list("event_type", flat=True))
    assert sorted(rules) == sorted(registered)
    assert services.ensure_default_rules(organization) == 0


def test_a_new_organization_gets_the_default_rules(django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        created = organization_services.create_organization(None, {"code": "FRESH", "name_en": "Fresh"})
    rules = set(NotificationRule.objects.for_org(created).values_list("event_type", flat=True))
    assert rules == {t.code for t in registry.all_types()} and rules >= SEEDED


def test_granting_a_role_tells_the_person_in_app_and_by_email(
    two_orgs, organization, person, outbox, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        role = rbac_services.create_role(None, organization, {"code": "KEEPER", "name_en": "Keeper"})
        rbac_services.assign_role(two_orgs.a.user, organization, {"user": person.pk, "role": role.pk})
    notification = Notification.objects.get()
    assert notification.user_id == person.pk
    assert notification.title == "Role granted: Keeper"
    assert [sent.message.to for sent in outbox] == [person.email.lower()]
    assert NotificationDelivery.objects.get().status == "SENT"


def test_creating_a_user_tells_the_organization_admins(two_orgs, organization, outbox):
    admin = two_orgs.new_user()
    assignment = grant(admin, organization, None)
    assignment.role.code = "ORG_ADMIN"
    assignment.role.save()
    newcomer = two_orgs.new_user()
    make_member(newcomer, organization)
    services.fan_out(
        "accounts.user.created", uuid.uuid4(), {"organization_id": str(organization.pk), "user_id": str(newcomer.pk)}
    )
    assert [n.user_id for n in Notification.objects.all()] == [admin.pk]


def test_a_password_reset_tells_the_person(organization, person, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        account_services._event(
            "accounts.user.password_reset_sent", None, user_id=person.pk, organization_id=organization.pk
        )
    assert Notification.objects.get().user_id == person.pk


def test_an_event_without_an_organization_notifies_nobody(person, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        account_services._event("accounts.user.created", None, user_id=person.pk, organization_id=None)
    assert not Notification.objects.exists()


def test_running_the_same_event_twice_creates_nothing_new(organization, person):
    event_id, payload = uuid.uuid4(), role_event(person, organization)
    first = services.fan_out("rbac.assignment.created", event_id, payload)
    again = services.fan_out("rbac.assignment.created", event_id, payload)
    assert first == again  # the same delivery, still waiting to be sent
    assert Notification.objects.count() == 1
    assert NotificationDelivery.objects.count() == 1


def test_a_person_matched_by_two_rules_gets_one_message_per_channel(organization, person):
    NotificationRule.objects.create(
        organization=organization,
        event_type="rbac.assignment.created",
        name="Second",
        channels=["EMAIL", "IN_APP"],
        recipients={"event_user": True},
    )
    services.fan_out("rbac.assignment.created", uuid.uuid4(), role_event(person, organization))
    assert Notification.objects.count() == 1
    assert NotificationDelivery.objects.count() == 1


def test_an_inactive_rule_sends_nothing(organization, person):
    NotificationRule.objects.for_org(organization).update(is_active=False)
    assert services.fan_out("rbac.assignment.created", uuid.uuid4(), role_event(person, organization)) == []
    assert not Notification.objects.exists()


def test_an_event_whose_object_is_gone_sends_nothing(organization):
    payload = {"organization_id": str(organization.pk), "assignment_id": str(uuid.uuid4())}
    assert services.fan_out("rbac.assignment.created", uuid.uuid4(), payload) == []


def test_each_recipient_reads_their_own_language(organization, person):
    UserPreferences.objects.create(user=person, language="bn")
    services.fan_out("rbac.assignment.created", uuid.uuid4(), role_event(person, organization))
    assert Notification.objects.get().title == "ভূমিকা প্রদান: রক্ষক"


def test_the_organizations_own_wording_wins(organization, person):
    NotificationTemplate.objects.create(
        organization=organization,
        event_type="rbac.assignment.created",
        channel="IN_APP",
        language="en",
        subject="Welcome to {{ role_name_en }}",
        body="Ask the office about your new duties.",
    )
    services.fan_out("rbac.assignment.created", uuid.uuid4(), role_event(person, organization))
    assert Notification.objects.get().title == "Welcome to Keeper"


def test_values_are_escaped_in_the_html_part_and_kept_out_of_mail_headers(organization, person):
    person.display_name = "<b>Mallory</b>\nBcc: spy@example.invalid"
    person.save()
    NotificationTemplate.objects.create(
        organization=organization,
        event_type="rbac.assignment.created",
        channel="EMAIL",
        language="en",
        subject="Hello {{ user_name }}",
        body="Hello {{ user_name }}",
    )
    services.fan_out("rbac.assignment.created", uuid.uuid4(), role_event(person, organization))
    delivery = NotificationDelivery.objects.get()
    assert "\n" not in delivery.subject
    assert "&lt;b&gt;Mallory" in delivery.body_html
    assert "<b>" not in delivery.body_html


def test_throttling_skips_a_second_message_inside_the_window(organization, person):
    NotificationRule.objects.for_org(organization).update(throttle_minutes=60)
    payload = role_event(person, organization)
    services.fan_out("rbac.assignment.created", uuid.uuid4(), payload)
    services.fan_out("rbac.assignment.created", uuid.uuid4(), payload)
    assert Notification.objects.count() == 1
    assert sorted(NotificationDelivery.objects.values_list("status", flat=True)) == ["QUEUED", "SKIPPED"]


class TestNewDevice:
    def admit(self, person, user_agent, rf):
        request = rf.get("/", HTTP_USER_AGENT=user_agent)
        sessions.admit(person, {"sid": uuid.uuid4().hex}, request)

    @pytest.fixture
    def signed_in_before(self, person):
        now = timezone.now()
        ApiSession.objects.create(
            user=person, keycloak_session_id="old", started_at=now, last_seen_at=now, user_agent=CHROME
        )
        cache.clear()
        return person

    def test_a_browser_never_seen_before_is_announced(
        self, signed_in_before, organization, rf, outbox, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks(execute=True):
            self.admit(signed_in_before, FIREFOX, rf)
        notification = Notification.objects.get()
        assert notification.event_type == "audit.login.new_device"
        assert "Firefox" in notification.body
        assert [sent.message.to for sent in outbox] == [signed_in_before.email.lower()]

    def test_a_known_browser_is_not(self, signed_in_before, organization, rf, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            self.admit(signed_in_before, CHROME, rf)
        assert not Notification.objects.exists()

    def test_the_very_first_sign_in_is_not(self, person, organization, rf, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            self.admit(person, FIREFOX, rf)
        assert not Notification.objects.exists()

    def test_somebody_without_an_organization_is_skipped(
        self, two_orgs, organization, rf, django_capture_on_commit_callbacks
    ):
        loner = two_orgs.new_user()
        now = timezone.now()
        ApiSession.objects.create(
            user=loner, keycloak_session_id="lone", started_at=now, last_seen_at=now, user_agent=CHROME
        )
        with django_capture_on_commit_callbacks(execute=True):
            self.admit(loner, FIREFOX, rf)
        assert not Notification.objects.exists()
