# Audit of phase 1 (2026-12-18)

Verdict: **CLEAN** (after the fixes below; one human-only item remains).

| Prompt | Auditor verdict | Gaps found | Resolution |
|---|---|---|---|
| 1.1 organizations backend | CLEAN | stale `docs/API.md` /me line | FIXED (doc) |
| 1.2 users, Keycloak admin | GAPS | `.env.example` lacks `KEYCLOAK_ADMIN_ADAPTER`, `SEED_DEMO_PASSWORD`, `MAILPIT_API_URL`; stale `FUTURE(1.1)` | **Needs human** (`.env*` is not readable or editable by the agent); comment fixed |
| 1.3 RBAC engine | CLEAN | none; DEFERRED to 4.2 (warehouse scope), 2.1 (audit app) | none |
| 1.4 enforcement | GAPS | stale "`permissions: []` until 1.4" in API.md | FIXED (doc) |
| 1.5 screens | GAPS | no employee form test; logo upload, bg/text colour, density not built; no two-org e2e switch | FIXED: employee create test added; rest DEVIATION-RECORDED in D-037; switch covered by vitest |
| 1.6 manual tests | GAPS | no cases for Profile, Employees, cost centres, memberships, reset, validity; no BUG rows; stale module docs; run-log count; TODO inconsistencies | FIXED: TC-ORG-06/07, TC-USR-08..10, TC-RBAC-07/08, BUG-001..003 rows, docs, counts |

Phase-wide: no `print` in app code, migrations contain no raw SQL (reversible), i18n parity OK, isolation harness and authorization matrices cover all routes, openapi.yaml matches the code.

Note: vitest failed intermittently only while several auditors ran tests in parallel on one machine; it passes serially and alone.
