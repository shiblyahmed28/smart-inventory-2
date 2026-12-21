# AGENTS.md: rules for every AI coding agent

These rules apply to every agent working on **Smart Inventory**: Claude Code, Codex, Kilo Code, Copilot,
Antigravity, or any model through OpenRouter. They apply to human developers too. This is the **only** file that
holds the rules; other tool files just point here. If a task conflicts with this file, stop and ask.

Smart Inventory is a self-hosted, ledger-driven inventory and warehouse management **product** by Shibly
Engineering Consortium (Dhaka), for public and private organizations with many users that do not want Odoo's
per-user licensing. Bangla + English. Works with or without barcode/RFID/BLE hardware. AI is a late, optional phase.

## Start here
1. `README.md`: what the system is
2. `TODO.md`: what's done, what's next, open bugs and change requests
3. `docs/STRUCTURE.md`: architecture and folder map
4. The doc for your task: the prompt in `docs/prompts/`, `docs/modules/<module>.md`, or `docs/change-requests/CR-NNN.md`
5. `docs/DECISIONS.md`: never re-decide something already decided there
6. `docs/CONCEPT.md` is the original business concept (authoritative baseline). Every deviation from it is a D-entry.

## Stack (fixed; a change needs a D-entry)
- Backend: Python 3.13, Django 6.1 (upgrade to 6.2 LTS in sub-phase 14.5), Django REST Framework, drf-spectacular
- Database: PostgreSQL 18 (UUIDv7 primary keys), `NUMERIC` for quantities and money
- Async: Celery 5 + Redis 7 (Celery beat for schedules)
- Identity: Keycloak 26 in **this project's own** Docker Compose (own realm `smart-inventory`), OIDC Authorization Code + PKCE, MFA
- Frontend: React 19, TypeScript (strict), Vite 8, Ant Design 6 (CSS-variables mode), TanStack Query 5, React Router, i18next (bn/en)
- PDF / Excel: WeasyPrint (bundled Bangla fonts), openpyxl
- Tests: pytest + pytest-django + factory_boy, Vitest + Testing Library, Playwright (e2e), Locust (load, phase 14)
- Runtime: Docker Compose; production on a Linux VM behind Nginx. No Kubernetes, microservices, Kafka, GraphQL or CDN assets (air-gapped installs must work).

## Architecture rules
- One business module = one Django app = one frontend folder with the **same name**:
  platform apps in `backend/core/<app>/` (organizations, accounts, rbac, audit, files, settings_registry,
  notifications, plus `common` for shared base code), business apps in `backend/apps/<app>/`, screens in
  `frontend/src/features/<app>/`. The full list is in `docs/STRUCTURE.md`.
- **Business logic lives only in `services.py`** (writes) and `selectors.py` (reads). Views, serializers and React
  components stay thin. A `views.py` over ~500 lines means logic leaked into it: split it into services.
- An app never writes another app's models. It calls the other app's services/selectors or reacts to its events.
  `import-linter` contracts in CI enforce this.
- All frontend HTTP calls go through `frontend/src/api/`.
- External systems (SMTP, SMS gateways, Keycloak Admin API, label printers, RFID/BLE readers, accounting
  exports, LLM) sit behind an adapter interface in `<app>/adapters/` with a `MockAdapter`; a setting chooses the
  implementation. The demo must run with every adapter mocked.
- Settings come from environment variables (`.env`) for infrastructure, and from the Master Settings registry for
  business behaviour. Never hardcode hosts, keys, passwords or business rules.

## Inventory and security invariants (never break)
1. Inventory is ledger-driven: balances are a projection of immutable movements.
2. Posted movements are never updated or deleted (Python guard **and** Postgres trigger).
3. Negative stock is prohibited by default (warehouse setting may allow it; never for serialized items).
4. Available = On hand − Reserved, and Reserved never exceeds On hand (DB CHECK).
5. Approved requisitions reserve stock; the physical issue consumes the reservation.
6. Corrections are compensating (reversal) transactions. Opening stock is a transaction.
7. **One posting path:** only `backend/apps/inventory/services/posting.py::post_transaction()` writes movements
   and balances. Not imports, not admin, not migrations, not tests (tests call the service).
8. Inventory operations are atomic: one DB transaction, row locks in a fixed order.
9. Duplicate requests are prevented: mutating stock/workflow endpoints require an `Idempotency-Key`.
10. Barcode/QR/RFID/BLE only identify stock; the system works with no hardware. The official location and a
    hardware-detected location are different fields, and hardware never changes official stock.
11. **Organization isolation:** every business table has `organization_id`; a cross-organization read is a
    critical bug.
12. **Warehouse scope is authorization.** Every endpoint, queryset, report, dashboard, export, search,
    notification and background job uses `core.rbac.selectors.effective_scope()`. Out-of-scope objects return 404.
13. React is never the security boundary. Hiding a button is convenience only.
14. Users are deactivated, never deleted. Historical records are never casually deleted (soft delete for masters).
15. Quantities `NUMERIC(18,6)`, money `NUMERIC(20,6)`; never `float`. Store UTC, show Asia/Dhaka. Fiscal year July–June (setting).
16. Keycloak owns passwords. The app never stores, logs or shows a password. Secrets saved in the DB (SMTP, SMS,
    webhooks) are encrypted and write-only in the API.
17. AI may read scope-filtered data and recommend; it never posts, approves, edits or deletes anything.
18. Client differences are configuration (settings, custom fields, terminology, approval chains, number series,
    print templates, module flags, industry profiles). No `if client == …` anywhere.

## Data rules
- Every model change gets a migration. **Never edit or delete an existing migration**, and never reset the
  database to make an error go away. Raw SQL (triggers, special indexes) goes in `RunSQL` with reverse SQL.
- Demo data lives only in `python manage.py seed_demo` (and fixtures it loads). Nothing hardcoded in views or UI.
- Master data uses soft delete (`is_active`); documents use status fields; the ledger has no delete at all.
- Primary keys are UUIDv7; business numbers (`REQ-2026-000123`, OID `INV-2026-000001`) come from the number-series service.

## UI and theme rules
- The theme is `docs/mockup/theme.html`. The design tokens and their Ant Design token names are in
  `docs/mockup/README.md`. Four themes: **Classic (default), Light, Dark, Green**; switcher at the bottom of the sidebar.
- **Add no new colours, fonts or UI libraries** unless a DECISIONS.md entry approves it. Theme values live only in
  `frontend/src/theme/`.
- Every user-visible string goes through i18n with both `en` and `bn` keys (CI checks parity). Names entered by users
  have `name_en` + optional `name_bn`.
- Every screen works at 360 px width; scan screens are designed mobile-first. Every page has loading, empty and error states.
- Reuse the shared components in `frontend/src/components/`. Images and logos come from `docs/images/`.

## Quality rules
- Tests for every service function and every key API endpoint. For each new endpoint: allowed (2xx), no permission
  (403), out of scope (404), invalid input (400/422), other organization (404).
- For anything that posts stock: happy path, insufficient stock (nothing written), two concurrent posts, idempotent
  replay, reversal.
- For bugs, write a failing test first. **Never weaken, skip or delete a test to make it pass.**
- Lint: ruff + black + mypy (Python), ESLint + Prettier + `tsc` (TypeScript). `make check` must pass.
- Every acceptance criterion in a prompt maps to a test or a command whose output you show. "Should work" is not evidence.
- Keep the change to the task. Don't refactor or reformat unrelated files. Don't build features of later sub-phases;
  leave a `# FUTURE(<id>):` comment at the extension point instead.
- Adding a dependency requires a DECISIONS.md entry saying why.

## Git (D-019)
- **During the build (phases 0–8, up to `v1.0.0`):** work on `master` only. One commit per sub-phase:
  `feat(<module>): <id> <title>` with footer `Refs: <id>`. Tag `phase-<n>` when a phase closes; release tags at
  milestones (see `docs/prompts/README.md`).
- **After `v1.0.0`:** each change request on `cr/NNN-<slug>`, each bug on `fix/NNN-<slug>`, merged into `master`
  when tests pass. Phase sub-phases still commit to `master`.
- Never force-push, rewrite pushed history, delete tags or commit `.env`, dumps, build output or the legacy folder.

## Doc-update matrix (required at the end of every task)

| If you changed…                         | Update                                              |
|-----------------------------------------|-----------------------------------------------------|
| A model / table / field                 | `docs/DATABASE.md`                                  |
| An API endpoint or its permissions      | `docs/API.md`                                       |
| Added a module or moved folders         | `docs/STRUCTURE.md` + `docs/modules/<module>.md`    |
| Business behaviour / workflow           | `docs/modules/<module>.md` (+ `docs/REQUIREMENTS.md` if scope changed) |
| A permission code                       | `docs/modules/rbac.md` (permission catalogue)       |
| A setting definition or module flag     | `docs/modules/settings_registry.md`                 |
| An env var                              | `.env.example` + `docs/DEPLOY.md`                   |
| Deployment steps, ports, services       | `docs/DEPLOY.md`                                    |
| Users, roles, seed data, test steps     | `docs/MANUALS.md`                                   |
| Chose a library / pattern / trade-off   | `docs/DECISIONS.md`                                 |
| **Always**                              | `TODO.md` (move the item, update "Due now") + `CHANGELOG.md` (Unreleased) |
| A phase closes                          | also rewrite `STATUS.md` and end the report with what to do next |

## Definition of done
- [ ] Every acceptance criterion in the prompt or CR is met, with evidence
- [ ] `make check` passes (tests + lint + types); `make e2e` when the prompt says so
- [ ] Migrations created where needed, none edited
- [ ] Docs updated following the matrix above
- [ ] One commit (see Git)
- [ ] Report printed (format below)

## Report format (end of every task)
```
✅ Completed: <id> — <title>
➡️ Next: <next prompt file or command>
📋 Next to-do: <one thing for the human to check>
⚠️ Needs you: <human-only actions, or "nothing">

| # | Acceptance criterion | PASS/FAIL | Evidence (test name / command output) |
Files changed: …   Commands to run: …   Decisions recorded: …   Left TBD: …   Commit: <hash>
```

## When to ask (and when not to)
Ask only when: a choice is irreversible or expensive (ledger model, valuation semantics, auth flow, production
data); two docs contradict and DECISIONS.md does not settle it; you need something only a human has (secrets,
servers, client documents, devices); or a test cannot pass without breaking a rule here. Otherwise choose the
simplest option that follows the docs, record a D-entry, and continue. Never invent client facts: write `TBD`.

## Lessons from the earlier build (do not repeat)
The first version (kept outside git as `smart-inventory-legacy/`, read-only reference) worked but:
- put 99 models in one Django app and the whole UI in one 724-line file → one module = one app = one feature folder;
- committed demo passwords and client secrets in README/markdown files → secrets only in `.env`; `gitleaks` in CI and pre-commit;
- borrowed another project's Keycloak with password grant, `*` web origins and OTP off → own realm, PKCE only, explicit origins, MFA available;
- committed build output and caches → `.gitignore` above;
- marked whole phases "passed" with ~10 tests → evidence per acceptance criterion.
You may read the legacy code for ideas (tables, QA test plans, AI action-proposal pattern) but never copy files
wholesale or import from it.

## Never
- Commit `.env`, a real secret, or a real password anywhere (MANUALS.md holds demo-only credentials).
- Edit or delete migrations, drop the database, or write stock outside the posting service.
- Put business logic in views or components, or hardcode demo data.
- Change files unrelated to the task, or build later sub-phases early.
- Invent requirements. If something is unclear, write `TBD` in the doc and ask.

## Commands
```bash
make up            # docker compose up -d --build (postgres, redis, keycloak, backend, worker, beat, frontend, nginx, mailpit)
make migrate       # python manage.py migrate
make seed          # python manage.py seed_demo
make check         # ruff, black --check, mypy, import-linter, pytest, eslint, tsc, vitest, i18n parity
make test          # backend + frontend unit tests only
make e2e           # Playwright against the running stack
make ledger-verify # rebuild balances from the ledger and compare (from sub-phase 5.2)
make logs s=backend
```
