# Audit of phase 2 (2026-12-18)

Verdict: **CLEAN** (after the fixes below; one human-only item remains).

| Prompt | Auditor verdict | Gaps found | Resolution |
|---|---|---|---|
| 2.1 audit, sessions, files (backend) | CLEAN | none (DEVIATION-RECORDED: login events and sessions have no `organization_id`, D-039 (4)) | none |
| 2.2 settings registry | CLEAN | audit rows for terminology create/remove and number series create were written but not asserted | FIXED: tests added (`test_create_and_remove_are_audited`, `test_create_is_audited`) |
| 2.3 notification engine, e-mail | GAPS | `.env.example` does not list `EMAIL_ADAPTER`, `ADMIN_NOTIFICATION_EMAIL` (also `KEYCLOAK_EVENTS_ADAPTER`, `FILE_STORAGE_ADAPTER`, `ATTACHMENTS_ROOT`, `GEOIP_DB_PATH`) | **Needs human** (`.env*` is not readable or editable by the agent); all are documented in `docs/DEPLOY.md` |
| 2.4 screens | CLEAN | none; the auditor could not check mockup fidelity by test (no screenshot comparison). DEVIATION-RECORDED: three backend endpoints beyond the prompt (D-042) | I looked at Master Settings on desktop and at 360 px in Bangla; fidelity of the other screens rests on token-only CSS and the 360 px / four-theme e2e |
| 2.5 manual tests, docs | GAPS | stale `FUTURE(2.2)` in `docs/STRUCTURE.md`; no functional manual case for sign-in history, My sessions / My sign-ins, History panel, Modules, notification list, rule create/edit, e-mail log | FIXED: STRUCTURE.md corrected; TC-AUD-13..15, TC-SET-11, TC-NTF-11..13 added, with new vitest tests for my sign-ins, rule creation and the e-mail log tab |

Phase-wide checks:
- No `print` in application code; no hardcoded secrets (the only password literal is the documented demo-only one, `docs/MANUALS.md`).
- Migrations: `audit.0002` is the only raw SQL and has reverse SQL; `make migrate-check` clean; no existing migration edited.
- i18n parity OK (9 namespaces). Authorization matrix and role matrix cover every route (`test_every_route_is_in_the_table`); isolation tests for audit and files.
- Docs: all routes appear in `docs/API.md`, all phase 2 tables and columns in `docs/DATABASE.md`, `openapi.yaml` regenerated with no change; every permission code was registered in 2.1-2.3 and documented there.
- Manual cases: 40 (TC-AUD-01..15, TC-SET-01..11, TC-NTF-01..13, TC-UI-01), logged in `docs/MANUALS.md`.

Not covered, by decision or limit:
- TC-AUD-09 (raw SQL `UPDATE` on the audit table) was not run on the dev database: the auto-mode check blocked it. The automated test `test_append_only.py` runs the same statements.
- Saving an SMTP password on the dev stack needs `FIELD_ENCRYPTION_KEY` in the dev `.env` (human).
- Attachment/History panel placement on pages has component tests but no page-level test; later modules add their own.

Final gates: `make check` exit 0 (1030 backend, 141 frontend), `make migrate-check` exit 0, `make e2e` 20 passed.

Note: running auditors in parallel on one machine clashed on the shared test database (`test_smart_inventory`); every real failure was re-run alone and passed.
