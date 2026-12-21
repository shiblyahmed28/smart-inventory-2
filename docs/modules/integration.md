# Module: Imports, integration, printing, industry profiles

Backend app: `backend/apps/imports/, backend/apps/integration/, backend/apps/printing/, backend/apps/profiles/` · Frontend: `frontend/src/features/imports/, integration/, printing/, profiles/` · Built in: 3.5, 13.1–13.5 · Status: see TODO.md

## Purpose
Getting data in and out and configuring a client fast: Excel/CSV imports with dry-run; external REST API for other systems with scoped client-credentials clients, ID mappings and signed webhooks; accounting journal export and employee sync; editable print templates; industry profiles (settings bundles); SMS adapter.

## Users and permissions
| Role / permission | Can |
|---|---|
| `imports.job.run` | imports |
| `integration.api_client.manage`, `integration.webhook.manage` | API clients, webhooks |
| `integration.accounting_export.run` | journal export (sensitive) |
| `printing.template.manage` | print templates |
| `profiles.profile.apply` | apply industry profiles |

## Entities
ImportJob (+ rows, file hash, dry-run result), IntegrationSystem (↔ Keycloak confidential client + role assignment), ExternalIdMapping, WebhookEndpoint/Delivery, GlAccountMapping, AccountingExportBatch, PrintTemplate (doc type, language, html, css, version), IndustryProfile (code, version, applied), SmsConfiguration/Delivery.
(Full columns: `docs/DATABASE.md`.)

## Workflow
No document state machine in this module.

## Business rules
1. Imports call the same services as the UI; dry-run writes nothing; re-importing the same file is idempotent.
2. Integration clients use the same scope engine as users (a client scoped to WH-A cannot read WH-B).
3. Webhooks are signed (HMAC-SHA256), retried with backoff, replayable; 410 stops retries.
4. Journal batches balance (debits = credits) and a period cannot be exported twice without an explicit re-export; optional period lock.
5. Print templates render sandboxed; every printable document has bn and en defaults.
6. Profiles apply idempotently with a dry-run diff and never overwrite admin-changed values (conflict report). Profiles in this product: `generic_company`, `government_office` (D-021: no railway profile here).

## Screens
| Screen | Route | Mockup | API used |
|---|---|---|---|
| Import wizard (upload → errors → commit) | /admin/imports | theme.html#reports (pattern) | `/import-jobs/` |
| API clients, webhooks | /admin/integrations | list pattern | `/webhooks/`, `/external-mappings/` |
| Accounting export | /admin/accounting-export | theme.html#reports | `/accounting-exports/` |
| Print templates (editor + preview) | /admin/print-templates | theme.html#settings | `/print-templates/` |
| Industry profiles | /admin/profiles | theme.html#settings | `/industry-profiles/` |

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| AccountingExportAdapter | export(batch) → file | generic CSV | Tally Prime XML, iBAS++ CSV (layout TBD Q3) |
| SmsAdapter | send/status/balance | MockSmsAdapter | Bangladeshi gateways (TBD Q5) |
| WebhookSender | deliver(event) | local test receiver | client endpoints |

## Open points
- none

## As built (3.5): Excel import / export
- **App `apps.imports`**: models `ImportJob`, `ImportJobRow`; `workbook.py` (read and write .xlsx / .csv with openpyxl), `entities/` (one adapter per kind, all calling the **same services as the screens**), `services.py` (create_job, run_validation, start_commit, run_commit, discard, template/export/error files), `tasks.py` (`imports.validate_job`, `imports.commit_job`).
- **Kinds:** units, unit conversions, categories (column `path` such as `STATIONERY/PAPER`, parents first; a path never moves a category), item types, brands, manufacturers, items (key SKU, else the old code, else a new item with an automatic SKU; custom fields as `cf.<code>` columns), suppliers (+ custom fields), receiver parties (only the unlinked types; users, employees and units become parties on their own). **Warehouses and locations (4.2):** `WAREHOUSE` (key code; `status`; a blank unit leaves it; the organization's warehouse custom fields as `cf.<code>` columns since 4.4) and `LOCATION` (key warehouse + full code, parents before children; system locations excluded); **Opening stock (6.1, D-063):** `OPENING_STOCK` (columns warehouse, location, sku, qty, uom, unit_cost, lot_no, mfg_date, expiry_date, serial_no, remarks); needs `inventory.opening.post` organization-wide; one document per warehouse; no export; a file whose opening still stands is refused (422 `already_imported`).
- **Upsert** by business code: a row creates, changes or leaves the record as it is (`CREATE`, `UPDATE`, `UNCHANGED`); a blank cell on an existing record leaves that field alone, a cleared custom field cell clears it. Re-importing a file changes nothing.
- **Dry run** = the real services run inside a transaction that is rolled back, so the check finds exactly what a commit would. Nothing is written, no audit entry of the records, no number-series or SKU counter moves.
- **Modes:** `ALL_OR_NOTHING` imports only a file without errors, in one transaction (any failure at commit time undoes everything and the job is `FAILED`); `PER_ROW` imports the good rows and lists the others.
- **Permissions:** `imports.job.run` plus the master data write permission of the kind, organization-wide (D-048). The same permission codes guard exports.
- **Limits:** 20,000 rows and 10 MB per file. Speed is that of the services: about 30 ms per item (D-048).
- **Screen:** `/admin/imports`, upload → check preview (counts, rows, problems in English and Bangla) → import, plus the job history; the Items page links to it.
