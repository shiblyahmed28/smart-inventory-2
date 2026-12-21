"""The demo story's entitlement rule (9.7, docs/REQUIREMENTS.md §2 step 6): a requisitioner may draw five blue pens a
month; asking for more adds a step for the store in-charge. Story only, so test databases keep no rules."""

from __future__ import annotations

from decimal import Decimal

from apps.masterdata import selectors as masterdata
from core.accounts import selectors as accounts
from core.common.seeding import SeedContext, SeedResult, seeder
from core.organizations import selectors as organizations
from core.rbac import selectors as rbac

from .models import EntitlementRule
from .services import entitlements

DEMO_ORGANIZATION, PEN, PER_MONTH = "SPECTRUM-DEMO", "Ball Pen Blue", Decimal(5)


@seeder("entitlements", order=55, story=True)
def seed_entitlements(ctx: SeedContext) -> SeedResult:
    organization = next((o for o in organizations.active_organizations() if o.code == DEMO_ORGANIZATION), None)
    if organization is None:
        return SeedResult()
    pen = masterdata.items(organization).filter(name_en=PEN, is_active=True).first()
    roles = {r.code: r for r in rbac.roles(organization)}
    actor = accounts.users_of(organization).filter(username="orgadmin").first()
    if pen is None or actor is None or not {"REQUISITIONER", "STORE_INCHARGE"} <= roles.keys():
        return SeedResult()
    if EntitlementRule.objects.for_org(organization).filter(item=pen).exists():
        return SeedResult(existing=1)
    entitlements.create_rule(
        actor,
        organization,
        {
            "who_type": "ROLE",
            "role": roles["REQUISITIONER"].pk,
            "item": pen.pk,
            "qty": PER_MONTH,
            "period": "MONTH",
            "mode": "EXTRA_APPROVAL",
            "extra_role": roles["STORE_INCHARGE"].pk,
        },
    )
    return SeedResult(created=1)
