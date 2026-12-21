"""Default notification rules for the demo organizations."""

from core.common.seeding import SeedContext, SeedResult, seeder
from core.organizations import selectors as organizations

from .services import ensure_default_rules


@seeder("notifications", order=60)
def seed_notification_rules(ctx: SeedContext) -> SeedResult:
    created = sum(ensure_default_rules(organization) for organization in organizations.active_organizations())
    return SeedResult(created=created)
