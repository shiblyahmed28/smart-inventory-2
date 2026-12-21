# STATUS: Smart Inventory

One-page snapshot. Updated at the end of every sub-phase and rewritten when a phase closes (with `TODO.md`).
Details: `TODO.md` (board), `CHANGELOG.md` (history), `docs/reports/` (audits and reviews).

**Updated:** 2026-12-20 · **Branch:** `master` · **Last:** phase 9 closed (tag `phase-9`) · **Pushed:** `master` and the tag with this close

## Where we are
| Phase | State |
|---|---|
| 0 Foundation | CLOSED (tags `phase-0`, `v0.1.0`) |
| 1 Organizations, users, RBAC | CLOSED (tag `phase-1`) |
| 2 Audit, settings and notifications | CLOSED (tag `phase-2`) |
| 3 Master data and Excel import | CLOSED (tag `phase-3`) |
| 4 Warehouses and locations | CLOSED (tag `phase-4`) |
| 5 Inventory engine | CLOSED (tag `phase-5`) |
| 6 Stock documents and transfers | CLOSED (tag `phase-6`) |
| 7 Barcode, QR and scanning | CLOSED (tag `phase-7`) |
| 8 Dashboards, reports, v1.0.0 | CLOSED (tags `phase-8`, `v1.0.0`); VM deployment pending |
| 9 Approvals, requisitions, custody | CLOSED (tag `phase-9`) |
| 10-14 | not started |

## Due now
1. `/start-task 10.1` (purchase requisitions). The build is paused after phase 9 at the owner's request.
2. Needs you: demo VM address, SSH access and sub-domain; add `APP_HOSTNAME`, `APP_PUBLIC_URL`, `APP_PORT` to `.env.example` (and check `FIELD_ENCRYPTION_KEY` is listed there).
3. Owner: decide whether missing the 3.5 criterion "10,000 items imported in under 2 minutes" is acceptable until phase 14 (D-048 (10)).

## Last check results (phase 9 close, 2026-12-20)
`make check` OK (2888 backend tests + 2 timing, 291 frontend, lint, types, import-linter, i18n parity) · Playwright 97 passed, 10 skipped (the demo story: 10/10 on a fresh demo stack at 9.7, before the audit and review fixes) · `ledger_verify` agrees · `make migrate-check` OK · audit CLEAN (`docs/reports/audit-phase-9.md`) · review FAIL (a lock-order deadlock), fixed and re-reviewed (`docs/reports/review-phase-9.md`).
Browser: Playwright drives a real browser. No hand walk by a person. Not run: real scanner, phone camera, printed labels, a real VM.

## Open items for the human
- `.env.example`: add `EMAIL_ADAPTER`, `ADMIN_NOTIFICATION_EMAIL`, `KEYCLOAK_EVENTS_ADAPTER`, `FILE_STORAGE_ADAPTER`, `ATTACHMENTS_ROOT`, `GEOIP_DB_PATH`, `KEYCLOAK_ADMIN_ADAPTER`, `SEED_DEMO_PASSWORD`, `MAILPIT_API_URL` (documented in `docs/DEPLOY.md`).
- Production only: create the non-owner database role and run `manage.py harden_privileges --role <role>` after each migrate (docs/DEPLOY.md).
- `make e2e` posts permanent stock into whatever database the stack uses; `make seed a="--reset"` then fails there.
- Saving an SMTP password on the dev stack needs `FIELD_ENCRYPTION_KEY` in the dev `.env`; real Gmail needs an app password there.
- `.env.example`: also add `LABEL_PRINTER_ADAPTER`.
- Scanning: try a real USB/Bluetooth scanner and a phone camera over HTTPS.
- Labels: try a printed label with a real scanner and, for ZPL, a real printer.
- Browser login has no MFA yet (D-029).
- Tests run on every core (D-049); lower the load with `make check JOBS=4`. On this machine nginx is published on 18080: run `E2E_BASE_URL=http://localhost:18080 make e2e`.
- Phase 9, TBD with the client: whether handing custody to another person needs approval. 
- Phase 9: goods issued before custody tracking have no custody record.
- Production upgrade: new default notification rules come only from a seed command (`FUTURE(14.3)`).

- Pull request #1 (`master` into `main`) is open on GitHub: merge or close it.
- Decide whether receiving a transfer must scan items that require it (7.2).

## Next command
`/start-task 10.1`
