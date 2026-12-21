# SI-CR-01: Stock pool and grade dimensions on the ledger

> **Apply in the Smart Inventory repo, not in BR.** Copy this file to the Smart Inventory repo as `docs/change-requests/CR-101.md` and run it with `/change-request` (Claude Code) or paste: *"Execute docs/change-requests/CR-101.md exactly. Follow AGENTS.md."* It is generic product work that BR needs (see BR `docs/DECISIONS.md`).

| Field | Value |
|---|---|
| Requested by | BR P-Way MMS edition (Shibly) |
| Date | 2026-12-17 |
| Status | approved |
| When | After the SI phase that builds the inventory ledger and stock documents (before any stock data exists if possible). |
| Area | inventory ledger, balances, stock documents |

## Request
A stock line must be identified by warehouse + item + **pool** + **grade** (+ location/lot as SI already does). *Pool* is a configurable bucket the organisation uses for purpose-based holdings (e.g. Imprest, Petty, Relief Train). *Grade* is the condition (e.g. New, Second-hand, Unserviceable). The same item can be held in several pools and grades.

## Impact analysis (the agent fills this in before writing code)
| Area | Affected | Detail |
|---|---|---|
| Modules | yes | inventory (posting, balances, reservations, transfers, documents, selectors, reports), masterdata or inventory for the two masters, workflow (requisition holds and issue, custody write-off), imports (opening stock), analytics widgets |
| Database / migrations | yes | New `StockPool`, `StockGrade`, `ItemPool`. `pool_id`, `grade_id` on movement, balance, transaction line, document line, transfer line, reservation. Balance unique key and lock order gain both. Data migration fills defaults. Append-only trigger on movements blocks a backfill by UPDATE: use `ADD COLUMN` with a per-organization default that does not fire row triggers, or a reviewed trigger pause in the migration (to be proven on a copy) |
| API endpoints | yes | CRUD for pools and grades; `pool` / `grade` fields on every document, transfer, reservation and opening-stock payload; filters on stock, movement and report APIs; new pool move document |
| Screens | yes | Pool and grade admin; pickers on document, transfer and issue forms; columns and filters on stock screens, shown only with more than one active pool / grade |
| Tests | yes | Posting (two pools, negative check per pool+grade, concurrency, replay, reversal), ledger property test, `ledger_verify`, endpoint matrices, migration test, UI visibility test |
| Docs to update | yes | DATABASE, API, modules/inventory, modules/rbac (permissions), DECISIONS, MANUALS, TODO, CHANGELOG |

**Risk:** high, because it changes the ledger key, the posting signature and the lock order (AGENTS invariants 1, 2, 7, 8). **Effort:** L

**Already supported:** no. There is no pool or grade anywhere.

**Open choice (needs an answer before code): what `StockGrade.value_factor` does.** Valuation pools are per item (and warehouse) today (D-007, D-057).
- (a) *Recommended:* store it, do not use it in valuation; one average / FIFO queue per item as now. Smallest change.
- (b) Grade joins the valuation key: each grade has its own cost; `value_factor` sets the default cost of stock entering a grade. Changes D-007.

**Decided (2026-12-20, Shibly):** choice (a). `value_factor` is stored and not used in valuation.

**Assumptions:** a pool move is one transaction type (`POOL_MOVE`, number prefix `PMV`) with its own permission `inventory.pool.move`; a transfer keeps pool and grade; returns may name the grade they come back in; grade changes use the same document as pool moves.

## Task
1. Masters `StockPool(code, name_bn, name_en, color, active, sort)` and `StockGrade(code, name_bn, name_en, value_factor, active, sort)` per organisation, with a default pool and default grade so organisations that don't use them see no change.
2. Add `pool` and `grade` (non-null, default = org defaults) to ledger entries, balances, document lines, reservations and transfers; include them in the balance uniqueness key and in the posting service signature.
3. Optional per-item allowed pools (`ItemPool` M2M); posting rejects a disallowed pool when the item has a list.
4. Pool move document type (out of one pool, into another, same warehouse) through normal posting.
5. Reports and APIs accept `pool`/`grade` filters; UI shows them only when the org has more than one active pool/grade (setting).
6. Data migration: existing rows get the defaults.

First check whether the product already does this. If it does, only add the missing tests and record "already supported" in this file.

## Acceptance criteria
- [ ] Posting the same item into two pools creates two balance rows (test)
- [ ] Negative-stock check is per pool+grade (test)
- [ ] Orgs with only defaults see no new columns in UI (test)
- [ ] Ledger property tests still pass
- [ ] All existing tests pass; new tests cover every new behaviour
- [ ] Migrations added, none edited; docs updated per the SI AGENTS.md matrix

## Approval
- [x] Approved by Shibly (2026-12-20)

## Build plan and survey (2026-12-20)
Branch `cr/101-stock-pool-grade`. Release tag when done: `v1.1.4`. Choice (a) is decided.

**Design**
- `StockPool`, `StockGrade` (with `is_default`, one per organization by partial unique index), `ItemPool`; defaults made
  by `services/defaults.ensure_defaults` and by the data migration.
- Non-null `pool`, `grade` on `InventoryMovement`, `InventoryBalance`, `TransactionLine`, `StockDocumentLine`,
  `StockTransferLine`, `StockReservation`; nullable `to_pool`, `to_grade` (None: same) on posting, transaction and
  document lines.
- `PostingLine.pool_id/grade_id = None` means the organization's default; for a serialized unit (also cascaded
  contents) take them from the balance that holds it.
- Balance key and lock order: (warehouse, location, item, lot, unit, status, pool, grade). Valuation keys unchanged.
- `POOL_MOVE` (`PMV`, permission `inventory.pool.move`): same location and status, pool and/or grade differ.

**Watch out**
- `posting.py`: `Key`, `_key`, `_lock_balances` (filter and ORDER BY), `_consume`, `_same_request`, reversal line
  rebuild, and `_value`'s `priced` dict, keyed by (line, location, status): it collides for a pool move.
- `selectors.py` ledger-verify SQL (two queries group by the balance key) and the reservation key in
  `services/reservations.py`.
- Other users of the key: `services/{transfers,reorder,units}.py`, `services/documents/*`, `dashboard_`, `presence`,
  `search_`, `report_selectors`, `api/{views,serializers}_{stock,transfers}`, `workflow/services/{custody,fulfilment}`,
  `identification/services/sessions.py`, opening import, seed and seed_story.
- Migration: movements and posted transaction lines are guarded by triggers (`0002_ledger_triggers.py`). Backfill
  inside the migration with `ALTER TABLE … DISABLE TRIGGER` / `ENABLE TRIGGER` for those two named triggers only,
  and prove it on a copy of the dev database (and `make ledger-verify`) before running `make migrate`.

**Order:** masters and migrations, posting with tests, documents / transfers / workflow / imports, API and filters,
screens (hidden while one active pool / grade), docs.

## Result (2026-12-21)
Built as planned (D-089). Acceptance: two pools give two balances and the negative check is per pool and grade
(`apps/inventory/tests/test_pools.py`); the API, permissions and other organization are in `test_pools_api.py` and
`tests/authz`; existing ledger property tests pass; migrations `inventory.0017`–`0020` added, none edited, the backfill
proved on a copy of the dev database with `ledger_verify`.
Left out, not in the acceptance criteria: pool and grade columns in the Excel opening-stock import and in the
stock-balance report.
