from __future__ import annotations

import io

import pytest
from django.core.management import call_command

from core.notifications.models import NotificationRule

pytestmark = pytest.mark.django_db


def test_an_upgrade_adds_only_the_missing_rules(two_orgs):
    org = two_orgs.a.organization
    call_command("sync_notification_rules", stdout=io.StringIO())
    rules = NotificationRule.objects.for_org(org)
    total = rules.count()
    first, second = rules.order_by("event_type")[:2]
    first.is_active = False
    first.save()
    second.delete()
    out = io.StringIO()
    call_command("sync_notification_rules", stdout=out)
    assert rules.count() == total and f"{org.code}: 1 rule(s) added" in out.getvalue()
    first.refresh_from_db()
    assert not first.is_active
