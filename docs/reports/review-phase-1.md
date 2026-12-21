# Review of phase 1 (2026-12-18)

Verdict: **FAIL** (two blockers). Reviewer did not run tests; `.env.example` could not be read.

## Blockers
- **B1 Role editing bypasses the can't-grant guard.** `core/rbac/services.py` `update_role` / `set_role_active` / `_guard_role_permissions`; role endpoints are organization-wide. A holder of `rbac.role.edit` can widen a role's `default_scope_type`, edit a role they hold themselves, add a permission they hold only in one unit onto a role others hold organization-wide, or deactivate `ORG_ADMIN`. Fix: require the editor's scope to contain the resulting reach (or ORGANIZATION scope for role edit/create), refuse editing a role the actor holds, tests for both.
- **B2 Cross-organization identity takeover.** Users are global (D-033(4)) but any organization admin with `users.user.edit` can add a user from another organization as a member (`organizations/services.py add_membership`), change their global e-mail/name/unit, deactivate them, or send a reset e-mail (`accounts/services.py update_user, deactivate_user, reset`). Fix: identity writes on a user who belongs to more than one organization are super-admin only (or need the actor to hold the permission in every organization of that user); adding a non-local user as a member is super-admin only; isolation tests.

## Should fix
S1 cost centres not unit-scoped though API.md says so · S2 `head_user` not checked against the organization's users · S3 any `orgs.organization.manage` holder can deactivate their own organization; docs disagree on who manages fiscal years · S4 TC-RBAC-07 marked PASS but a past `valid_to` alone is accepted (only `valid_to < valid_from` is refused) · S5 Keycloak admin adapter defaults to `mock` when DEBUG is off (fail at startup); `.env.example` still lacks 3 variables (human) · S6 `/memberships/` and `/role-assignments/` not limited to the caller's unit scope · S7 `UserProfile.org_unit` is one global value for a multi-organization user · S8 organizations writes publish no domain events (audit trail gap for 2.1) · S9 deactivating a membership leaves role assignments effective outside requests.

## Nice to have
N1 duplicate-assignment check has no DB unique constraint · N2 `apply_scope` fails open if `request.scope` is None · N3 `HasPermission` mutates the view · N4 seed one user in two organizations.

## Verified OK
No inventory writes or floats; migrations new and untouched, constraints present; organization context, `effective_scope` (union, dates, cache and version bump), assignment guards, fail-closed enforcement with system check, route × role matrix and isolation harness; no password stored or logged; no skipped tests; no new colours, fonts or dependencies; docs and D-032..D-037 present.

## Outcome (2026-12-18)
B1, B2 and S1-S9 fixed with failing tests first (commits aad890f, 0fcad85, 945ae16; D-038). Re-review: PASS WITH FIXES (no blockers), its S1-S6 fixed too. Final verdict: **PASS**. Carried over: N2 (only a super admin edits a role all of whose holders are org-wide), N3 (warehouse reach, 4.2), N4 (more `organizations.*` events), N6, N7 (duplicate-assignment DB constraint, `apply_scope` fail-open note, seed a shared user).
