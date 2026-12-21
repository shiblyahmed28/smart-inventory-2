# Module: Dashboards, reports, snapshots, search

Backend app: `backend/apps/analytics/` · Frontend: `frontend/src/features/analytics/` · Built in: 8.1–8.6 · Status: see TODO.md

## Purpose
One dashboard engine and one report engine, both using the same scope engine as the API. Monthly immutable snapshots with an automatic report email, and the global search in the header.

## Users and permissions
| Role / permission | Can |
|---|---|
| `analytics.dashboard.view` | operational dashboard |
| `analytics.dashboard.management_view` | management dashboard (values, trends) |
| `analytics.dashboard.manage` | the default layout of a role |
| `analytics.report.view` | the report screens and data |
| `analytics.report.export` | any file; on top of the role's per-format access to the report |
| `analytics.report.manage` | report access and defaults |
| `analytics.snapshot.view` | monthly snapshots |

## Entities
Dashboard, DashboardWidget, SavedDashboardLayout, ReportDefinition (code-registered) + ReportColumn + ReportRoleAccess (VIEW/EXPORT_PDF/EXPORT_XLSX/EXPORT_CSV), SavedReport, ReportExecution (params, rows, file, status, duration), MonthlySnapshot + SnapshotLine + SnapshotPlace (opening/in/out/closing qty & value; immutable).
(Full columns: `docs/DATABASE.md`.)

## Workflow
No document state machine in this module.

## Business rules
1. Every widget, report, export, snapshot email and search result is filtered by `effective_scope`. Totals are computed after filtering.
2. The column chooser drives screen, PDF, XLSX and CSV identically.
3. Large reports (> 5,000 rows or PDF > 20 pages) run in Celery and notify when ready.
4. Every export is audited (who, what, filters, row count).
5. Snapshots: 00:30 Asia/Dhaka, from the set day (default day 1), for the previous month; immutable; closing = next opening.
6. PDFs carry organization branding and render Bangla; CSV is UTF-8 with BOM.

## Screens
| Screen | Route | Mockup | API used |
|---|---|---|---|
| Dashboard (operational / management) | / | theme.html#dashboard | `/dashboards/`, `/dashboard-widgets/{code}/data/` |
| Report list, saved, history | /reports, /reports/saved, /reports/history | list pattern | `/reports/`, `/saved-reports/`, `/report-executions/` |
| Report runner | /reports/run/{code} | theme.html#reports | `/reports/{code}/data/`, `/reports/{code}/export/`, `/saved-reports/` |
| Monthly snapshots | /reports/snapshots | list pattern | `/snapshots/` |
| Global search (header) | all pages | theme.html header | `/search/` |

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| — | | | |

## Standard report pack (8.5)
Stock balance · Stock valuation · Item ledger / bin card · Movement register · Receipts register · Issues register (by receiver type, department, purpose) · Transfers & in-transit · Low stock / reorder · Near expiry · Damaged / quarantined / lost · Slow-moving & non-moving · Stock ageing · Opening stock statement · User activity · Audit trail export. Later phases add requisition, procurement, custody, audit-variance and disposal reports.

### As built (8.5, D-077)
| Code | Rows | Filters besides warehouses | Money |
|---|---|---|---|
| `stock_balance` | item per warehouse (or combined) | category, item text | value, average cost |
| `stock_valuation` | the same, needs `inventory.stock.view_value` | category, item text | all |
| `item_ledger` | per warehouse: opening balance, then one line per transaction with the running balance | **item** (required), period | none |
| `movement_register` | every movement | period, category, item text | value |
| `receipts_register`, `issues_register`, `opening_statement` | one line per document line; reversed documents left out. Issues show receiver, receiver type, department and purpose | period, category, item text; issues also receiver type, department and purpose | unit cost, value |
| `transfers` | one line per transfer line (not cancelled), with dispatched, received and still in transit; shown if either end is in scope | period (by transfer date), category, item text | none |
| `low_stock` | open and acknowledged reorder warnings | category, item text | none |
| `near_expiry` | lots on hand expiring within N days (default `inventory.expiry_alert_days`), expired ones included | days, category, item text | none |
| `held_stock` | stock in a status that cannot be issued, except in transit | category, item text | value |
| `slow_moving` | item and warehouse not issued from for N days (default 90) and first received longer ago than that | days, category, item text | value |
| `stock_ageing` | on hand split into 0-30, 31-90, 91-180 and over 180 days, oldest assumed to leave first | category, item text | none |
| `requisitions_outstanding`, `requisitions_issued` (9.4) | requisition lines waiting, or all submitted ones: asked, approved, issued, still owed; needs `workflow.requisition.view` | period, category, item text | none |
| `entitlement_usage` (9.4) | drawn in the current period per active rule and person; needs `workflow.entitlement.manage` | none | none |
| `custody_outstanding`, `custody_overdue` (9.6) | returnable items with people, or past their date; needs `workflow.custody.manage` | category, item text | none |
| `user_activity`, `audit_trail` | audit log by person and action, or entry by entry; not about warehouses; need `audit.log.view` for the whole organization | period, text | none |

- A period that is not given is the last 30 days (transfers 90, audit trail 7, opening statement about three years).
- A report is listed only for someone who holds its data permission.
- Default access: ORG_ADMIN, STORE_INCHARGE, SUPERVISOR, MANAGEMENT view and export; AUDITOR and STORE_KEEPER view. The
  two audit reports: ORG_ADMIN view and export, AUDITOR view.
- Every page of every warehouse report answers in under 2 s on 10,000 movements (`test_report_volume.py`), and the
  item's history uses the index `inv_mov_item_wh_time_idx`.
- Export buttons: stock enquiry, ledger, stock-in, stock-out, transfers, reorder. Off, with the reason, while the page
  filters by something the report cannot; the registers then cover the last 30 days.

## Snapshots and search as built (8.6, D-078)
- A snapshot is one finished month: per warehouse, item and lot the opening, in, out and closing quantity and value,
  what was reserved, and where the closing quantity lay. Figures come from the ledger; a transaction counts by what it
  changed for the line (a move between shelves or statuses is neither in nor out). Value is quantity x average cost at
  that moment; what averaging moved besides is `revaluation_value`, so opening + in - out + revaluation = closing.
- Beat runs `analytics.monthly_snapshots` at 00:30; from `analytics.monthly_snapshot_day` (default 1) on it takes last
  month's if missing. `manage.py backfill_snapshots --from YYYY-MM [--to] [--org]` takes older months (no e-mail,
  reservations unknown).
- `inventory.monthly_snapshot_ready` mails a PDF and an XLSX statement (per warehouse, then consolidated) to the rule's
  recipients, each with their own warehouses only; people with the same reach share one file. Outside addresses get
  nothing.
- Header search: items (SKU, names, legacy code), units (OID, serial), lots, documents and transfers (number), locations
  (code). FUTURE(13.4): the advanced search page.

## KPIs (8.1)
Stock value, items in stock, low-stock count, near-expiry count, pending approvals, transfers in transit, today's receipts/issues, damaged/quarantined; charts: receipts vs issues trend, top issued items, stock by category/warehouse, ABC split.

## As built (8.1, D-073)
Operational widgets: items in stock, warehouses, low stock, out of stock, expiring soon, damaged or quarantined, waiting
for approval, on the way, receipts and issues today, receipts/issues trend, stock by warehouse, items to reorder, recent
activity. Management: stock value, value trend, stock by category (top branch), most issued, ABC split, with some of the
operational ones. Trends are per day up to 62 days, then per month. Reversed documents count nowhere in the flows.

## Screens as built (8.2, D-074)
`/`: the operational and, with the permission, the management dashboard; period, warehouse and category filters; edit
mode (drag by the title, resize, hide, show again, save, back to the default). Saved with the layout: the filters.

## Report engine (8.3, D-075)
- A report is a definition in code (`reports/`): columns (type, default, money permission), filters, default access by
  role code, and a function that returns its rows for the warehouses given. One sample: **Stock balance**.
- Per role and report: VIEW, EXPORT_PDF, EXPORT_XLSX, EXPORT_CSV. A role with no row of its own has the report's
  default (stock balance: ORG_ADMIN, STORE_INCHARGE, SUPERVISOR, MANAGEMENT all; STORE_KEEPER and AUDITOR view).
- An action reaches only the warehouses of the assignments whose role grants it, within what the person sees.
- Money columns are offered only when the person may see values in every warehouse counted.
- `separate`: a section and subtotal per warehouse. `combined`: one row per item over all of them.
- More than `analytics.report_async_rows` rows (5,000), or a PDF over `analytics.report_pdf_pages` (20, at 30 rows a
  page): made by the worker, announced in-app (`analytics.report.ready` / `.failed`), downloaded by signed link.
  A PDF stops at 20,000 rows and a workbook at 500,000; CSV has no limit.
- Every export is an execution row and an audit entry.

## Report screens (8.4, D-076)
The runner: by warehouse or combined, warehouses, category, search, the column ticks, **Run**; CSV/XLSX/PDF only for the
formats the person has; **Save as…**; totals, row count and which warehouses are counted. The stock enquiry has an
**Export** button.

## Open points
- Background report files are kept; no expiry or clean-up yet: TBD (14.2).
- No screen for report access (API only): TBD.
- No screen for the default layout of a role (API only): TBD.
- Item filter and location filter (CONCEPT §70) are not offered: TBD.
