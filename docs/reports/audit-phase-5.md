# Audit of phase 5: inventory engine

Date: 2026-12-19 · Prompts 5.1 to 5.7 · Auditor: seven `subphase-auditor` runs (Opus) + phase-wide checks.
Code audited: `f5ad44c`. Each auditor ran its pytest against a private test database (`audit51` to `audit57`).

| Prompt | Auditor verdict | Resolution |
|---|---|---|
| 5.1 Ledger models | GAPS | Fixed |
| 5.2 Posting service | BUGS | Fixed |
| 5.3 Valuation | BUGS | Fixed |
| 5.4 Lots, units, identifiers | BUGS | Fixed; one open question |
| 5.5 Read API | CLEAN | Nothing to fix |
| 5.6 Screens | BUGS | Fixed |
| 5.7 Manual tests and docs | GAPS | Fixed |

## Audit: 5.6 Screens
Verdict: **BUGS**. 4 test files / 52 vitest and i18n parity run by the auditor.

| Item | Status | Evidence / what is missing |
|---|---|---|
| Filters, saved filters, export placeholders, ledger viewer, transaction page, Reverse, lot list, QtyInput, MoneyText, states, 360 px, useCan, decimals as strings, docs | DONE | `features/inventory/*`, `inventory.test.tsx`, `stock-phase5.spec.ts` |
| Routes under `/stock`, small API additions | DEVIATION-RECORDED | D-060 |
| B1: unit drill-down, item Stock tab, bin card, unit History page by 25 while the API sends 50 | BROKEN | `UnitsDrawer.tsx`, `ItemTabs.tsx` (two tables), `UnitPage.tsx`: no `page_size` sent; rows hidden, later pages 404 |
| B2: unit contents show English names in Bangla | BROKEN | `UnitPage.tsx` `itemName(child, '')` |
| Untranslated `reason_code`, `last_detection_source`, reversal warnings | PARTIAL | `TransactionPage.tsx`, `UnitPage.tsx` |
| Totals are a second table (mockup: table footer); no Columns button; one tag style for all tracking modes | PARTIAL | `StockPage.tsx`; `docs/mockup/theme.html#stock` |
| Ledger filter from a link (`?item=`, `?lot=`, `?unit=`) is not shown on the page | PARTIAL | `LedgerPage.tsx` |

## Audit: 5.1 Ledger models, statuses, triggers and constraints
Verdict: **GAPS**. 57 targeted tests passed on `test_audit51`; `makemigrations --check` clean.

| Item | Status | Evidence / what is missing |
|---|---|---|
| Models, statuses, CHECKs, indexes, movement trigger, reasons, events, setting, docs, commit | DONE | `apps/inventory/models/*`, `migrations/0001-0002`, `test_triggers.py`, `test_balance_constraints.py`, `test_defaults.py` |
| POSTED → REVERSED accepts a link to any transaction (a draft receipt, even another organization's); reachable by raw SQL or a misused ORM only | PARTIAL | `0002_ledger_triggers.py` checks only `reversed_by_id IS NOT NULL`; `models/transaction.py` `save()` the same |
| `post` fixture writes the ledger directly (AGENTS.md invariant 7: tests call the service) | PARTIAL | `apps/inventory/tests/conftest.py`; `test_single_posting_path.py` skips `/tests/` |
| A draft-to-reversed test matches any error (`match=""`) | PARTIAL | `test_triggers.py` |
| Comments name a wrong command and a wrong migration | PARTIAL | `0002_ledger_triggers.py` (`harden_ledger_privileges`), `models/guards.py` ("migration 0001") |

## Audit: 5.2 Posting service
Verdict: **BUGS** (low severity). 98 targeted tests passed on `audit52`; `lint-imports` clean; `ledger_verify` on dev exit 0.

| Item | Status | Evidence / what is missing |
|---|---|---|
| Request, validation, UOM, locks, availability, writes, numbering, audit, events, retry, reversal, `ledger_verify`, contracts, concurrency and property tests, docs | DONE | `services/posting.py`, `test_posting*.py`, `tests/concurrency/` |
| Valuation left at zero in 5.2 | DEVIATION-RECORDED | D-056 (9); 5.3 added it |
| Reservations | DEFERRED | 6.5 |
| An identical replay is 409 when `unit_cost` has more than 6 decimals (value is computed from the unrounded cost) | BROKEN | `posting.py` `_resolve` / `_same_request` |
| A non-numeric quantity raises instead of 400 (no caller can send one today) | note | `posting.py` `_quantity` |

## Audit: 5.5 Read API and reversal
Verdict: **CLEAN**. 473 targeted tests passed on `audit55`.

| Item | Status | Evidence / what is missing |
|---|---|---|
| Selectors, endpoints, scope, values, totals, bin card, cursor pages, reversal with Idempotency-Key, authorization tests, docs | DONE | `selectors.py`, `api/views_stock.py`, `test_stock_api.py`, `tests/authz/*` |
| Reversal that touches a warehouse outside scope answers 403 `scope_too_narrow` | DEVIATION-RECORDED | D-059 (7) |
| Not graded: transaction lines still carry location ids of hidden warehouses (codes are hidden); destination-only users get 404 on a transfer's transaction (6.4) | note | `serializers_stock.py` `LineSerializer` |

## Audit: 5.4 Lots, units, identifiers
Verdict: **BUGS**. 499 targeted tests passed on `audit54`; `ledger_verify` and `makemigrations --check` clean.

| Item | Status | Evidence / what is missing |
|---|---|---|
| Lots, units, FKs, OIDs, identifiers, location barcodes, posting rules, parent/child, API, hardware fields untouched, acceptance criteria, docs | DONE | `models/units.py`, `services/{tracking,units,identifiers}.py`, `test_units*.py` |
| `POST /units/{id}/attach/` answers 409 `not_same_place` (not 404) for a parent in a warehouse outside scope, so it reveals the unit exists | BROKEN | `services/units.py` `_lock()` filters the parent by organization only |
| An external identifier registered as primary takes "primary" from the internal barcode (the prompt does not decide this; `modules/identification.md` calls internal barcodes authoritative) | note | `services/identifiers.py` |

## Audit: 5.3 Valuation
Verdict: **BUGS**. 497 targeted tests passed on `audit53`; `ledger_verify` on dev exit 0; 14 probes.

| Item | Status | Evidence / what is missing |
|---|---|---|
| Methods, scope setting, pools, cost layers, FIFO locking, transfers, `ledger_verify`, value API, acceptance criteria, docs | DONE | `services/valuation.py`, `test_valuation*.py` |
| Reversal behaviour of weighted-average pools and used FIFO layers | DEVIATION-RECORDED | D-057 (7) |
| `unit_cost` scale is not checked: replay is 409, stored price and booked value disagree | BROKEN | `posting.py` (same as the 5.2 finding) |
| `# FUTURE:` marker has no sub-phase id | PARTIAL | `services/valuation.py` |
| API.md still says "none yet (5.6)" for the screen of `/item-valuations/` | PARTIAL | `docs/API.md` |

## Audit: 5.7 Manual tests and docs check
Verdict: **GAPS**. 663 targeted tests passed on `audit57`; `openapi.yaml` identical to the code.

| Item | Status | Evidence / what is missing |
|---|---|---|
| TC-LED-01..30, cited tests exist, live claims match the specs, API / DATABASE / rbac / settings / STRUCTURE docs, authorization matrix, commit | DONE | `docs/MANUALS.md`, `e2e/phase5-cases.spec.ts`, `tests/authz/*` |
| The property test (5.2 acceptance) has no case; TC-LED-02 and 03 cite tests that do not prove them | PARTIAL | `docs/MANUALS.md` |
| Stale `FUTURE(5.1)` sentence | PARTIAL | `docs/modules/warehouses.md` |
| No other-organization test for `/stock/available/`, unit actions, identifier deactivate | PARTIAL | `test_stock_api.py`, `test_units_api.py` |

## Resolution

| Prompt | Fixed in | Not changed, and why |
|---|---|---|
| 5.1 | `7eb74c7`: migration `0008`, fixture posts through the service, exact error match, `guards.py` comment | The wrong command name stays in the comment of migration `0002` (migrations are never edited); `0008` states the right one |
| 5.2 | `c81abde`: cost and quantity are checked before storing | — |
| 5.3 | `5cd52e3`: `FUTURE(TBD)` marker (no sub-phase covers landed cost), API.md | — |
| 5.4 | `bf8b953`: hidden parent is 404, other-organization tests | External identifier taking "primary" from the internal barcode: open question for the owner |
| 5.5 | nothing to fix | — |
| 5.6 | `b817baf`: page size, Bangla names, reasons, warnings, totals footer, tracking badges, ledger filter chips | "Columns button missing" was wrong: `DataTable` has it. `last_detection_source` is data written by hardware (DEFERRED 16.x) |
| 5.7 | `044fe6f`: citations, TC-LED-31, stale sentence, `/stock/available/` isolation | — |

## Phase-wide checks
- Authorization matrix and role matrix list all phase 5 URLs; other-organization tests now cover the remaining ones.
- i18n parity OK (13 namespaces). No `print` or hardcoded secret in the inventory code; gitleaks passed on every commit.
- Inventory migrations `0001`–`0007` reversed to zero and reapplied on a scratch database; `make migrate-check` passed with `0008`. The reverse SQL of `0008` restores the old function.
- Docs match the code (checked by the auditors); `docs/openapi.yaml` identical to the code.
- Manual cases TC-LED-01..31 in `MANUALS.md`.

## Gates
- `make check`: exit 0 (pytest 2215, vitest 223). `make migrate-check`: OK. `make ledger-verify`: agrees, on the dev database and on the e2e copy.
- `make e2e`, on a copy of the dev database: **54 passed**. A first run failed 4 phase 2 specs because the copy had the demo admin's language set to Bangla and those specs expect English; no code change was needed.
- Browser: Playwright screenshots of the stock enquiry (English, Bangla dark, footer) and the ledger filter chip. The other changed spots are covered by vitest only. Claude in Chrome was not used.

Found outside this phase's scope and logged: BUG-008 (row count digits).

## Final verdict: CLEAN
