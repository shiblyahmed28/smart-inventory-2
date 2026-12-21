"""Give organizations that already exist the default rule of events added since they were set up (after an upgrade).
A rule the organization has (changed or switched off) is left as it is."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand

from core.organizations import selectors as organizations

from ... import services


class Command(BaseCommand):
    help = "Add the default notification rule of every event an organization has no rule for."

    def handle(self, *args: Any, **options: Any) -> None:
        for organization in organizations.active_organizations():
            made = services.ensure_default_rules(organization)
            self.stdout.write(f"{organization.code}: {made} rule(s) added")
