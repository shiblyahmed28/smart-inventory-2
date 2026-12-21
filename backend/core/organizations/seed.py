"""Demo organizations and their org units (docs/MANUALS.md: Spectrum Demo Ltd., and DEMO-2 for isolation checks).

Memberships and roles for the demo users are seeded with the RBAC seeder: the local user rows of the
Keycloak users only exist after their first sign-in until the user-administration adapter (1.2) links them.
"""

from __future__ import annotations

from django.utils import timezone

from core.common.seeding import SeedContext, SeedResult, seeder

from . import services
from .models import Organization, OrgUnit

ORGANIZATIONS = (
    ("SPECTRUM-DEMO", "Spectrum Demo Ltd.", "স্পেকট্রাম ডেমো লিমিটেড", "#1F4E79"),
    ("DEMO-2", "Demo Two Ltd.", "ডেমো টু লিমিটেড", "#2E7D32"),
)

# (code, name_en, name_bn, type, parent code) for SPECTRUM-DEMO; DEMO-2 gets a head office only.
SPECTRUM_UNITS = (
    ("HO", "Head Office", "প্রধান কার্যালয়", "HQ", None),
    ("ACC", "Accounts Section", "হিসাব শাখা", "DEPARTMENT", "HO"),
    ("ICT", "ICT Division", "আইসিটি বিভাগ", "DIVISION", "HO"),
    ("CTG", "Chattogram Region", "চট্টগ্রাম অঞ্চল", "ZONE", None),
)
DEMO2_UNITS = (("HO", "Head Office", "প্রধান কার্যালয়", "HQ", None),)


def _seed_units(organization: Organization, units: tuple[tuple[str, str, str, str, str | None], ...]) -> int:
    created = 0
    for code, name_en, name_bn, unit_type, parent_code in units:
        if OrgUnit.objects.for_org(organization).filter(code=code).exists():
            continue
        parent = OrgUnit.objects.for_org(organization).get(code=parent_code) if parent_code else None
        services.create_org_unit(
            None,
            organization,
            {
                "code": code,
                "name_en": name_en,
                "name_bn": name_bn,
                "type": unit_type,
                "parent": parent.pk if parent else None,
            },
        )
        created += 1
    return created


@seeder("organizations", order=20)
def seed_organizations(ctx: SeedContext) -> SeedResult:
    created = existing = 0
    for code, name_en, name_bn, colour in ORGANIZATIONS:
        organization = Organization.objects.filter(code=code).first()
        if organization is None:
            organization = services.create_organization(
                None,
                {"code": code, "name_en": name_en, "name_bn": name_bn, "brand_color": colour, "legal_name": name_en},
            )
            created += 1
        else:
            existing += 1
        created += _seed_units(organization, SPECTRUM_UNITS if code == "SPECTRUM-DEMO" else DEMO2_UNITS)
        services.get_or_create_fiscal_year(None, organization, timezone.localdate())
    return SeedResult(created=created, existing=existing)
