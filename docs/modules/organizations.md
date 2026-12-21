# Module: Organizations

Backend app: `backend/core/organizations/` · Frontend: `frontend/src/features/organizations/` · Built in: 1.1, 1.5 · Status: see TODO.md

## Purpose
Top-level data owner. One installation holds one or more organizations (companies of a group). Org units form a tree (HQ, division, department, zone, depot, office); cost centres and fiscal years (July–June by default) belong to an organization. Users join organizations through memberships and switch between them in the header.

## Users and permissions
| Role / permission | Can |
|---|---|
| Super Admin | create/deactivate/reactivate organizations, add a person who belongs to another organization, manage their identity (D-038) |
| `orgs.organization.manage` | edit own organization profile and branding |
| `orgs.unit.manage` | manage org units and cost centres (inside own unit scope) |
| `orgs.organization.manage` (also) | create fiscal years |
| any member | read own organizations, switch active organization |

## Entities
Organization (code, names bn/en, logo, brand colour, timezone, fiscal-year start, base currency, valuation method — locked after first posting, industry profile), OrgUnit (tree, type, head user), CostCentre, FiscalYear, OrganizationMembership (user, org, is_default).
(Full columns: `docs/DATABASE.md`.)

## Workflow
No document state machine in this module.

## Business rules
1. Every business row carries `organization_id`; querysets always filter by the active organization (`X-Organization-Id` header, must be a membership).
2. A user without a membership for the requested organization gets 403; Super Admin bypasses.
3. Brand colour is accepted only if contrast against white ≥ 4.5:1.
4. `fiscal_year_for(date, org)` decides the fiscal year (2026-06-30 → 2025-26, 2026-07-01 → 2026-27).
5. Organizations and org units are deactivated, never deleted.

## Screens
| Screen | Route | Mockup | API used |
|---|---|---|---|
| Organization profile & branding | /admin/organization | theme.html#settings (pattern) | `/organizations/` |
| Org unit tree | /admin/org-units | theme.html#warehouse (tree pattern) | `/org-units/` |
| Org switcher (header) | all pages | theme.html header | `/me/` |

**As built (1.5).** `frontend/src/features/organizations/` and `layouts/OrgSwitcher.tsx`. The switcher lists the user's organizations (from `/me/`), stores the choice in this browser (`si-org`), sends it as `X-Organization-Id` on every call and refreshes the data on screen; a remembered organization the user no longer belongs to is dropped. The profile page is read-only without `orgs.organization.manage`; the brand colour is checked for 4.5:1 contrast against white while typing. Applying the organization brand colour to everyone's theme is TBD. **Logo (2.4):** the organization page has a Logo card (upload a PNG, JPEG or WebP, or remove it; `orgs.organization.manage` and `files.attachment.upload`), and the sidebar shows it for every member in place of the product mark; the page also carries the Attachments and History panels of the record. The unit tree page creates, renames, moves (never under itself) and deactivates units for holders of `orgs.unit.manage`.

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| — | | | |

## Open points
- Cross-organization consolidated reports for group roles arrive in 13.4.

## As built (1.1, backend)
- Models: `Organization`, `OrgUnit`, `CostCentre`, `FiscalYear`, `OrganizationMembership` (`core/organizations/models.py`); logic in `services.py`, reads in `selectors.py`, HTTP in `api/`.
- **Organization context** (`context.py`, `permissions.py`): `X-Organization-Id` must be an active membership of an active organization (a super admin may name any active organization); no header uses the default membership; otherwise 403 `organization_forbidden`; a malformed header is 400. The permission class `IsOrganizationMember` sets `request.organization`; views call `current_organization(request)`. Out-of-organization objects are 404 because every queryset starts from `for_org()`.
- Superseded in 1.4: writes need `orgs.organization.manage` / `orgs.unit.manage` (only creating an organization stays super-admin); see "As built (1.5)" above and `docs/modules/rbac.md`.
- `fiscal_year_for(date, organization)` is a pure function of the organization's start month (July default: 2026-06-30 is 2025-26, 2026-07-01 is 2026-27; a January start gives calendar years); `get_or_create_fiscal_year` stores it.
- Brand colour: normalised to `#RRGGBB`, contrast on white at least 4.5:1 (`core/common/colors.py`, same rule as the frontend).
- Org unit moves are cycle-safe (400 `cycle`) and limited to depth 12; deactivating a unit with active children is 409.
- Memberships: one default per user (partial unique index); deactivating the default promotes another active membership.
- Seeder `organizations` (order 20): `SPECTRUM-DEMO` (Head Office, Accounts Section, ICT Division, Chattogram Region) and `DEMO-2` (Head Office), plus the current fiscal year. Demo memberships and role assignments are seeded by the `rbac` seeder (1.3).
- Isolation harness: `backend/tests/isolation/harness.py` (`assert_isolated`) with the fixtures `two_orgs`, `tenant_factory`, `client_for` (`core/organizations/tests/fixtures.py`). Every later organization-owned endpoint adds a test with it.
- Built later: screens (1.5) and permission codes (1.4). Not built yet: valuation-method lock (5.1), cross-organization reports (13.4). Logo: built in 2.4 (`logo_path` holds the id of an attachment of the organization).

