# Build plan and prompts: Smart Inventory

Run the prompts in order. Each one stands on its own and works in Claude Code, Codex, Kilo Code, Copilot, Antigravity or any OpenRouter model. After each prompt, check that its acceptance criteria are met (PASS/FAIL table in the report) and that `TODO.md` was updated.

Prompt file names: `phase-XX-YY-<slug>.md` · change requests: `cr-NNN-<slug>.md` (see `docs/change-requests/_TEMPLATE.md`).

## How to run the build

### One-time setup (human)
1. Install Docker Desktop (WSL2 on Windows) or Docker Engine, Git, `make`; optionally Python 3.13, Node 26 LTS, pnpm.
2. Unzip this pack as `smart-inventory/`, then `git init -b master && git add -A && git commit -m "docs: prompt pack"`.
3. Optional: unzip the old system next to it as `smart-inventory-legacy/` (reference only; it is git-ignored).
4. `cp .env.example .env` and fill local values. Put real email passwords only in `.env`, never in chat or prompts.

### Claude Code (recommended: Opus)
```text
/model opus
Read AGENTS.md, TODO.md, docs/STRUCTURE.md and docs/prompts/README.md. Skim docs/REQUIREMENTS.md and docs/DECISIONS.md.
Do not write code yet. Reply with (1) a 10-line summary of the system, (2) any contradiction between the docs that
DECISIONS.md does not settle, (3) the exact command you will run next. Then wait for my "go".
```
Then: `/start-task 0.1` → review the report → `/start-task 0.2` … At the end of each phase: `/audit-phase <n>` then `/phase-done <n>`. Lost? `/where`. Start a fresh session at every phase boundary.

### Other agents (Codex, Kilo Code, Copilot, Antigravity, OpenRouter models)
Open the next prompt file from the table below and paste: *"Execute docs/prompts/<file> exactly. Follow AGENTS.md."* One prompt per session. With small-context models, start a new chat for every prompt. At a phase end, paste the phase checklist below.

### Phase-end checklist (any agent)
1. Re-read every prompt of the phase; for each acceptance criterion find the test or command that proves it; build what is missing with a test.
2. `make check`, `make e2e`, `make migrate-check` (from 0.2), `make ledger-verify` (from 5.2) all green.
3. Update `CHANGELOG.md` (move Unreleased into a version at milestones), `TODO.md` (phase closed), regenerate `docs/openapi.yaml`.
4. Commit `chore: close phase <n>` (footer `Refs: Phase <n>`), tag `phase-<n>` (+ the milestone tag below).

### What only the human can do
| When | Action |
|---|---|
| 0.3 | Approve the pinned version + SHA-256 of the Keycloak email-OTP extension the agent proposes |
| 2.3 | For real email: put the SMTP/Gmail app password in `.env` (Mailpit needs nothing) |
| 8.7 | Give the demo VM, SSH access and sub-domain (REQUIREMENTS Q1); run certbot if asked |
| 14.4 | Client server access, client SMTP, AD/LDAP details, UAT participants, client data files |
| 15.3 | Decide whether Ollama runs on the VM (CPU, 16 GB+ RAM recommended) |
| any | Answer open questions in `docs/REQUIREMENTS.md` §10 |

## Milestones

| After phase | Tag | What you can demo |
|---|---|---|
| 0 | `v0.1.0` | Keycloak login with MFA, app shell from the mockup, four themes, Bangla/English, CI |
| 8 | `v1.0.0` | Complete core inventory on the demo VM: masters, documents, transfers, labels, scanning, dashboards, reports, monthly email |
| 13 | `v1.4.0` | Approvals, requisitions, procurement, outbound, warehouse operations, integrations, profiles |
| 14 | `v1.5.0` | Production-ready pilot at the first client |
| 15 | `v1.6.0` | Forecasts, reorder suggestions, anomalies, local read-only assistant |
| 16 | `v1.7.0` | Optional RFID/BLE modules with simulators |
| 17 | `v2.0.0` | Reusable platform core for other Spectrum products |

## Plan

| Phase | Sub-phase | Prompt file | Status |
|-------|-----------|-------------|--------|
| 0 Foundation | 0.1 Repo scaffold, Docker Compose, Makefile, CI | `phase-00-01-scaffold-docker.md` | ☑ |
|   | 0.2 Backend skeleton and shared core | `phase-00-02-backend-core.md` | ☑ |
|   | 0.3 Keycloak identity: realm as code, JWT, JIT users | `phase-00-03-keycloak-identity.md` | ☑ |
|   | 0.4 Frontend shell from the mockup, login, themes, i18n | `phase-00-04-frontend-shell.md` | ☑ |
|   | 0.5 Celery, seed_demo framework, email smoke test, tooling | `phase-00-05-quality-seed-celery.md` | ☑ |
| | phase close | `/audit-phase 0` + `/phase-done 0` (or checklist above) | ☐ |
| 1 Organizations, users and RBAC | 1.1 Organizations, org units, fiscal years, memberships (backend) | `phase-01-01-organizations-backend.md` | ☑ |
|   | 1.2 Users, profiles, employees, preferences, Keycloak admin adapter | `phase-01-02-users-keycloak-admin.md` | ☑ |
|   | 1.3 RBAC engine: permission registry, roles, scoped assignments | `phase-01-03-rbac-engine.md` | ☑ |
|   | 1.4 Enforce permissions everywhere, /me permissions, authorization matrix | `phase-01-04-rbac-enforcement.md` | ☑ |
|   | 1.5 Screens: organization, users, employees, roles, preferences | `phase-01-05-org-users-roles-ui.md` | ☑ |
|   | 1.6 Phase 1 manual tests and docs check | `phase-01-06-phase1-manual-tests.md` | ☑ |
| | phase close | `/audit-phase 1` + `/phase-done 1` (or checklist above) | ☐ |
| 2 Audit, settings and notifications | 2.1 Audit log, login history, sessions, force logout, attachments (backend) | `phase-02-01-audit-sessions-files.md` | ☑ |
|   | 2.2 Master Settings registry, module flags, terminology, number series | `phase-02-02-settings-registry.md` | ☑ |
|   | 2.3 Notification engine and email configuration | `phase-02-03-notifications-email.md` | ☑ |
|   | 2.4 Screens: audit, sessions, Master Settings, notifications | `phase-02-04-admin-screens.md` | ☑ |
|   | 2.5 Phase 2 manual tests and docs check | `phase-02-05-phase2-manual-tests.md` | ☑ |
| | phase close | `/audit-phase 2` + `/phase-done 2` (or checklist above) | ☐ |
| 3 Master data | 3.1 UOM, conversions, categories, item types, brands, manufacturers | `phase-03-01-uom-categories-types.md` | ☑ |
|   | 3.2 Items / SKU and custom fields (backend) | `phase-03-02-items-custom-fields.md` | ☑ |
|   | 3.3 Suppliers and receiver parties (backend) | `phase-03-03-suppliers-parties.md` | ☑ |
|   | 3.4 Screens: master data and setup checklist | `phase-03-04-masterdata-ui.md` | ☑ |
|   | 3.5 Excel import / export with dry-run | `phase-03-05-imports.md` | ☑ |
|   | 3.6 Phase 3 manual tests and docs check | `phase-03-06-phase3-manual-tests.md` | ☑ |
| | phase close | `/audit-phase 3` + `/phase-done 3` (or checklist above) | ☑ |
| 4 Warehouses | 4.1 Warehouses, location levels, location tree, capacity (backend) | `phase-04-01-warehouses-locations.md` | ☑ |
|   | 4.2 Warehouse scope completion, team, item-warehouse policies | `phase-04-02-warehouse-scope-policies.md` | ☑ |
|   | 4.3 Screens: warehouses, location tree, team, policies | `phase-04-03-warehouses-ui.md` | ☑ |
|   | 4.4 Phase 4 manual tests and docs check | `phase-04-04-phase4-manual-tests.md` | ☑ |
| | phase close | `/audit-phase 4` + `/phase-done 4` (or checklist above) | ☐ |
| 5 Inventory engine | 5.1 Ledger models, statuses, triggers and constraints | `phase-05-01-ledger-models.md` | ☑ |
|   | 5.2 Posting service: atomic, locked, idempotent, reversible | `phase-05-02-posting-service.md` | ☑ |
|   | 5.3 Valuation: weighted average, FIFO, specific identification | `phase-05-03-valuation.md` | ☑ |
|   | 5.4 Lots, serialized units with OIDs, identifier abstraction | `phase-05-04-lots-units-identifiers.md` | ☑ |
|   | 5.5 Stock enquiry, ledger, bin card and reverse APIs | `phase-05-05-inventory-read-api.md` | ☑ |
|   | 5.6 Screens: stock enquiry, ledger viewer, item stock tab | `phase-05-06-stock-enquiry-ui.md` | ☑ |
|   | 5.7 Phase 5 manual tests and docs check | `phase-05-07-phase5-manual-tests.md` | ☑ |
| | phase close | `/audit-phase 5` + `/phase-done 5` (or checklist above) | ☑ |
| 6 Stock documents and transfers | 6.1 Opening stock (manual and Excel) | `phase-06-01-opening-stock.md` | ☑ |
|   | 6.2 Stock in and stock out documents (backend) | `phase-06-02-stock-in-out.md` | ☑ |
|   | 6.3 Returns with inspection, adjustments, status changes (backend) | `phase-06-03-returns-adjustments.md` | ☑ |
|   | 6.4 Screens: stock in, stock out, return, adjustment, status change | `phase-06-04-stock-documents-ui.md` | ☑ |
|   | 6.5 Reservations and transfers with in-transit (backend) | `phase-06-05-transfers-reservations.md` | ☑ |
|   | 6.6 Screens: transfers and in-transit | `phase-06-06-transfers-ui.md` | ☑ |
|   | 6.7 Reorder events, expiry alerts, low-stock notifications | `phase-06-07-reorder-expiry-alerts.md` | ☑ |
|   | 6.8 Phase 6 manual tests and docs check | `phase-06-08-phase6-manual-tests.md` | ☑ |
| | phase close | `/audit-phase 6` + `/phase-done 6` (or checklist above) | ☑ |
| 7 Barcode, QR and scanning | 7.1 Barcode/QR generation and label printing | `phase-07-01-labels.md` | ☑ |
|   | 7.2 Scan input, camera scanner and scan resolve | `phase-07-02-scan-components.md` | ☑ |
|   | 7.3 Identification policies (Disabled / Optional / Required) | `phase-07-03-identification-policies.md` | ☑ |
|   | 7.4 Mass stock in / out sessions and PWA scan screens | `phase-07-04-mass-scan-pwa.md` | ☑ |
|   | 7.5 Phase 7 manual tests and docs check | `phase-07-05-phase7-manual-tests.md` | ☑ |
| | phase close | `/audit-phase 7` + `/phase-done 7` (or checklist above) | ☐ |
| 8 Dashboards, reports and v1.0 release | 8.1 Dashboard engine (backend) | `phase-08-01-dashboard-engine.md` | ☑ |
|   | 8.2 Screens: dashboards | `phase-08-02-dashboard-ui.md` | ☑ |
|   | 8.3 Report engine: formats, column selection, access, background runs | `phase-08-03-report-engine.md` | ☑ |
|   | 8.4 Screens: report list and runner | `phase-08-04-report-runner-ui.md` | ☑ |
|   | 8.5 Standard report pack | `phase-08-05-standard-reports.md` | ☑ |
|   | 8.6 Monthly snapshots, monthly email, global search | `phase-08-06-snapshots-search.md` | ☑ |
|   | 8.7 v1.0.0: demo data, demo script, VM deployment | `phase-08-07-v1-demo-release.md` | ☑ |
|   | 8.8 Phase 8 manual tests and docs check | `phase-08-08-phase8-manual-tests.md` | ☑ |
| | phase close | `/audit-phase 8` + `/phase-done 8` (or checklist above) | ☑ |
| 9 Approvals, requisitions and custody | 9.1 Generic approval engine (backend) | `phase-09-01-approval-engine.md` | ☑ |
|   | 9.2 Screens: approvals inbox, timeline, chain designer | `phase-09-02-approval-ui.md` | ☑ |
|   | 9.3 Requisitions and entitlements (backend) | `phase-09-03-requisitions-entitlements.md` | ☑ |
|   | 9.4 Reserve on approval, issue against requisition, collection, handover | `phase-09-04-requisition-issue.md` | ☑ |
|   | 9.5 Screens: requisitions, store queue, collection | `phase-09-05-requisitions-ui.md` | ☑ |
|   | 9.6 Custody of returnable items | `phase-09-06-custody.md` | ☑ |
|   | 9.7 Phase 9 manual tests and docs check | `phase-09-07-phase9-manual-tests.md` | ☑ |
| | phase close | `/audit-phase 9` + `/phase-done 9` (or checklist above) | ☑ |
| 10 Procurement-lite | 10.1 Purchase requisitions | `phase-10-01-purchase-requisitions.md` | ☐ |
|   | 10.2 Purchase orders with revisions | `phase-10-02-purchase-orders.md` | ☐ |
|   | 10.3 Goods receipt against PO, inspection, supplier returns (backend) | `phase-10-03-goods-receipt.md` | ☐ |
|   | 10.4 Screens: goods receipt, inspection, supplier returns | `phase-10-04-goods-receipt-ui.md` | ☐ |
|   | 10.5 Phase 10 manual tests and docs check | `phase-10-05-phase10-manual-tests.md` | ☐ |
| | phase close | `/audit-phase 10` + `/phase-done 10` (or checklist above) | ☐ |
| 11 Outbound dispatch | 11.1 Dispatch orders, picking, packing, challan, proof of delivery (backend) | `phase-11-01-dispatch-backend.md` | ☐ |
|   | 11.2 Screens: dispatch, pick/pack on phone, challan, POD | `phase-11-02-dispatch-ui.md` | ☐ |
|   | 11.3 Phase 11 manual tests and docs check | `phase-11-03-phase11-manual-tests.md` | ☐ |
| | phase close | `/audit-phase 11` + `/phase-done 11` (or checklist above) | ☐ |
| 12 Warehouse operations | 12.1 Putaway rules and suggestions | `phase-12-01-putaway.md` | ☐ |
|   | 12.2 Physical audit / stock verification and cycle counts (backend) | `phase-12-02-physical-audit.md` | ☐ |
|   | 12.3 Screens: audit planning, counting on phone, variance review | `phase-12-03-physical-audit-ui.md` | ☐ |
|   | 12.4 Damage, quarantine, condemnation and disposal | `phase-12-04-condemnation-disposal.md` | ☐ |
|   | 12.5 Gate pass with scan verification | `phase-12-05-gate-pass.md` | ☐ |
|   | 12.6 Phase 12 manual tests and docs check | `phase-12-06-phase12-manual-tests.md` | ☐ |
| | phase close | `/audit-phase 12` + `/phase-done 12` (or checklist above) | ☐ |
| 13 Integration and customization | 13.1 External REST API, ID mappings, webhooks | `phase-13-01-external-api-webhooks.md` | ☐ |
|   | 13.2 Accounting journal export and employee sync | `phase-13-02-accounting-hr.md` | ☐ |
|   | 13.3 Print templates and numbering administration | `phase-13-03-print-templates.md` | ☐ |
|   | 13.4 Industry profiles, advanced search, report subscriptions, group reports | `phase-13-04-profiles-search-subscriptions.md` | ☐ |
|   | 13.5 SMS channel and SMS one-time codes | `phase-13-05-sms.md` | ☐ |
|   | 13.6 Phase 13 manual tests and docs check | `phase-13-06-phase13-manual-tests.md` | ☐ |
| | phase close | `/audit-phase 13` + `/phase-done 13` (or checklist above) | ☐ |
| 14 Production hardening and pilot | 14.1 Performance at target scale | `phase-14-01-performance.md` | ☐ |
|   | 14.2 Security review (OWASP ASVS L2) | `phase-14-02-security-review.md` | ☐ |
|   | 14.3 Operations: backups, monitoring, upgrades, offline bundle | `phase-14-03-operations.md` | ☐ |
|   | 14.4 Pilot deployment, UAT, manuals, v1.5.0 | `phase-14-04-pilot-deployment.md` | ☐ |
|   | 14.5 Upgrade to Django 6.2 LTS *(optional)* | `phase-14-05-django-lts-upgrade.md` | ☐ |
| | phase close | `/audit-phase 14` + `/phase-done 14` (or checklist above) | ☐ |
| 15 AI and intelligence | 15.1 Statistical forecasting, reorder suggestions, anomalies (backend) | `phase-15-01-forecasting-anomalies.md` | ☐ |
|   | 15.2 Screens: AI insights | `phase-15-02-ai-insights-ui.md` | ☐ |
|   | 15.3 Local LLM assistant with read-only tools | `phase-15-03-llm-assistant.md` | ☐ |
|   | 15.4 AI evaluation set and model choice | `phase-15-04-ai-eval.md` | ☐ |
| | phase close | `/audit-phase 15` + `/phase-done 15` (or checklist above) | ☐ |
| 16 Hardware: RFID and BLE (optional) | 16.1 Hardware adapter layer and simulators *(optional)* | `phase-16-01-hardware-layer.md` | ☐ |
|   | 16.2 RFID zone tracking and location mismatch *(optional)* | `phase-16-02-rfid-tracking.md` | ☐ |
|   | 16.3 BLE asset tracking *(optional)* | `phase-16-03-ble-tracking.md` | ☐ |
| | phase close | `/audit-phase 16` + `/phase-done 16` (or checklist above) | ☐ |
| 17 Platform extraction (optional) | 17.1 Reusable platform core packages *(optional)* | `phase-17-01-platform-packages.md` | ☐ |
| | phase close | `/audit-phase 17` + `/phase-done 17` (or checklist above) | ☐ |

**Total: 94 prompts** in 18 phases. Phase 16 (RFID/BLE) and 17 (platform extraction) are optional; 14.5 runs only after Django 6.2 LTS is released.

## Mapping from the concept's phases (DECISIONS B4)

| Concept phase | This plan |
|---|---|
| 0 Engineering foundation | 0 |
| 1A Platform core | 1–2 |
| 1B Warehouse & master data | 3–4 |
| 1C Inventory engine | 5–6 |
| 1D Barcode & QR | 7 |
| 1E Dashboard & reporting (v1.0.0) | 8 |
| 2 Operational workflow | 9, 6.5 (transfers), 12.1–12.3 (putaway, audit) |
| 3 RFID | 16.2 |
| 4 Bluetooth/BLE | 16.3 |
| 5 Integration & automation | 13.1–13.2, 3.5 |
| 6 Communication, security & gate pass | 13.5, 14.2, 12.5 |
| 7 Advanced warehouse | 10–12 |
| 8 AI | 15 |
| 9 Production hardening | 14 |
| 10 Multi-organization | data model in 1.1 (D-002); group reports 13.4 |
| 11 Platform extraction | 17 |
| 12 Advanced hardware/IoT | 16 + FUTURE |

## How to continue after a break
1. Open `TODO.md` → "In progress" / "Next" (or run `/where` in Claude Code).
2. Run the next prompt in the table above (in Claude Code: `/start-task <id>`).

## After v1.0.0: changes and bugs
Client change → `/change-request` (creates `docs/change-requests/CR-NNN.md`, impact analysis first, branch `cr/NNN-<slug>`, prompt `cr-NNN-<slug>.md`). Bug → `/fix-bug` (BUG-NNN in TODO.md, failing test first, branch `fix/NNN-<slug>`).
