# Phase 6.4: Screens: stock in, stock out, return, adjustment, status change

> Smart Inventory · Phase 6 — Stock documents and transfers · Previous: `phase-06-03-returns-adjustments.md` · Next: `phase-06-05-transfers-reservations.md`
> Runs in Claude Code (Opus) or any agent (Codex, Kilo Code, Copilot, Antigravity, OpenRouter models). It stands on its own.

## Context
Smart Inventory is a self-hosted, ledger-driven inventory and warehouse system (Django 6.1 + DRF, PostgreSQL 18, React 19 + TypeScript + Ant Design 6, Keycloak SSO, Celery/Redis, Docker Compose), Bangla + English. Everything up to 6.3 is built (see `TODO.md` → Done). This step builds the document screens store keepers use every day.

## Read first
- AGENTS.md (rules: follow them strictly)
- TODO.md
- docs/STRUCTURE.md
- docs/modules/inventory.md
- docs/mockup/README.md and docs/mockup/theme.html
- docs/CONCEPT.md §44, §46, §49 (business background)

## Task
1. Document form pattern like `theme.html#issue`: header fields, scan box placeholder (wired in 7.2), editable lines grid with `ItemPicker`, location select, lot/unit capture, `QtyInput` with available and base quantity, totals, Save draft / Post; Idempotency-Key per submit; returnable warning text.
2. List and detail pages for each document; detail shows lines, movements, attachments, audit, Reverse.
3. Warehouse detail gets a Stock tab (`FUTURE(6.4)` in `WarehouseDetailPage.tsx`) and the location capacity meter of `theme.html#warehouse`: how much of each location's capacity (quantity, weight, volume) is used, from `capacity_check` in `apps/warehouses/selectors.py` with the stock on hand (`FUTURE(6.4)` in `LocationsTab.tsx`). Add a vitest for the meter and a line to the TC-WH manual cases.
4. Use `docs/mockup/theme.html` and the tokens in `docs/mockup/README.md` (Ant Design tokens from `frontend/src/theme/`). Add no new colours, fonts or UI libraries. Every new string gets `en` and `bn` keys; every page has loading, empty and error states and works at 360 px.

**Do not touch:** transfers (6.6); printing templates (13.3) — use a simple print view now.

## Rules that matter most here
- Every business row has `organization_id`; every queryset filters by the active organization. Another organization's object returns 404.
- Do not build anything listed under 'Do not touch'. Leave a `# FUTURE(<id>):` comment at the extension point.
- React is never the security boundary: hide buttons with `useCan()`, but the API must reject the call anyway.
- Every visible string has `en` and `bn` i18n keys; user-entered names have `name_en` + optional `name_bn`; Bangla must render in UI, PDF and Excel.

## Acceptance criteria
- [ ] Playwright: receive → issue → return → inspect → adjust, then the stock enquiry shows the expected numbers
- [ ] Double-click on Post creates one transaction
- [ ] UI matches the mockup in all four themes and in Bangla and English; usable at 360 px; i18n parity check passes
- [ ] `make e2e` passes, including the new Playwright spec for this step
- [ ] Tests added and `make check` passes (pytest, ruff, black, mypy, import-linter, eslint, tsc, vitest)

## Update docs (required)
- `docs/modules/inventory.md`: Screens
- `TODO.md`: move "6.4" to Done (note anything left TBD)
- `CHANGELOG.md`: add an entry under Unreleased

## Commit
One commit on `master` (D-019): `feat(inventory): 6.4 screens: stock in, stock out, return, adjustment, status change` with footer `Refs: 6.4`.

## Finish with
The report format from `AGENTS.md` (✅ Completed / ➡️ Next / 📋 Next to-do / ⚠️ Needs you), then a table with every acceptance criterion marked PASS or FAIL with evidence (test name or command output), files changed, commands to run, anything left TBD, and the commit hash.
