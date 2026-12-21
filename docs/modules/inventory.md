# Module: Inventory engine and stock documents

Backend app: `backend/apps/inventory/` · Frontend: `frontend/src/features/inventory/` · Built in: 5.1–5.6, 6.1–6.7 · Status: **built** (engine and read screens 5.1–5.6, checked in 5.7; documents, transfers, reservations and reorder warnings 6.1–6.7, checked in 6.8 and the phase 6 audit; test cases in `docs/MANUALS.md`).

## Purpose
The heart of the system: an immutable ledger, balances per (warehouse, location, item, lot, unit, status, pool, grade), valuation, lots and serialized units with OIDs, the stock documents (opening, stock in, stock out, return, adjustment, status change), transfers with in-transit, reservations, stock enquiry, bin card and reorder events.

## Users and permissions
| Role / permission | Can |
|---|---|
| `inventory.stock.view` / `view_value` | stock enquiry, ledger; values |
| `inventory.opening.post` | opening stock (sensitive) |
| `inventory.stock_in.post`, `stock_out.post`, `return.post` | documents |
| `inventory.adjustment.post`, `status.change`, `transaction.reverse` | corrections (sensitive) |
| `inventory.transfer.create/approve/dispatch/receive` | transfers |
| `inventory.reservation.manage` | manual reservations |

## Entities
Reservations and transfers were built in 6.5, ReorderEvent in 6.7.

InventoryStatus (AVAILABLE, IN_TRANSIT, DAMAGED, QUARANTINED, LOST, EXPIRED, RETURNED, DISPOSED + org-defined; counts_as_stock, available_for_issue), InventoryTransaction (type, state DRAFT/POSTED/REVERSED, number, source document), TransactionLine, InventoryMovement (append-only), InventoryBalance (on_hand, reserved, value), ItemValuation, CostLayer, InventoryLot, InventoryUnit (OID, parent unit, official location, last detected location), StockDocument(+lines), StockReservation, StockTransfer(+lines, events), ReorderEvent.
(Full columns: `docs/DATABASE.md`.)

## Workflow
```mermaid
stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> POSTED: post_transaction()
  DRAFT --> CANCELLED
  POSTED --> REVERSED: reverse() creates opposite REVERSAL txn
  note right of POSTED: immutable
```

## Business rules
1. Only `services/posting.py::post_transaction()` writes movements and balances.
2. Locks in order (warehouse, location, item, lot, unit, status); missing balance rows created with ON CONFLICT DO NOTHING.
3. Available = on_hand − reserved; reserved ≤ on_hand (CHECK); no negative stock unless the warehouse setting allows (never serialized).
4. Mutations need an Idempotency-Key; replay returns the first response; same key + different body → 409.
5. Valuation: Weighted Average default, FIFO, Specific; locked after first posting.
6. Serialized lines are qty 1 per unit; LOT items need a lot; issuing a parent unit moves its children.
7. Posting never touches `last_detected_*` fields (hardware only).
8. Reorder evaluation runs after commit, on postings and reservations; one unresolved event per item+warehouse (partial unique index); it resolves when available rises above the point (6.7).

## Screens
| Screen | Route | Mockup | API used | Built |
|---|---|---|---|---|
| Stock enquiry (filters, saved filters, totals, unit drill-down; export buttons wait for 8.4) | `/stock` | theme.html#stock | `/stock/`, `/units/`, `/categories/tree/` | 5.6 |
| Ledger viewer | `/stock/ledger` (`?item=`, `?lot=`, `?unit=`) | list pattern | `/movements/` | 5.6 |
| Transaction (header, lines, movements, Audit, Reverse) | `/stock/transactions/:id` | detail pattern | `/transactions/{id}/`, `…/reverse/` | 5.6 |
| Unit (history, contents, identifiers) | `/stock/units/:id` | detail pattern | `/units/{id}/`, `…/history/`, `…/children/`, `/identifiers/` | 5.6 |
| Lots with expiry filter | `/stock/lots` | list pattern | `/lots/` | 5.6 |
| Item Stock tab; Ledger tab with bin card | `/items/:id?tab=stock` / `ledger` | theme.html#item | `/stock/`, `/movements/`, `/items/{id}/bin-card/` | 5.6 |
| Opening stock (grid; Import from Excel) | `/opening-stock` | theme.html#issue | `/opening-stock/` | 6.1 |
| Stock in, Stock out, Returns, Adjustments, Status changes: list (search, warehouse, state) | `/stock-in`, `/stock-out`, `/returns`, `/adjustments`, `/status-changes` | list pattern | `GET` on each | 6.4 |
| Document form (header, lines, lot and unit pickers, available hint, Save draft / Post / Cancel draft) | `…/new`, `…/:id` while a draft | theme.html#issue | `POST`, `PATCH`, `DELETE`, `…/post/`, `/inventory-statuses/`, `/adjustment-reasons/` | 6.4 |
| Document page (lines, movements, attachments, audit, Reverse, Print; Inspect on a return) | `…/:id` | detail pattern | `…/{id}/`, `/transactions/{id}/`, `/returns/{id}/inspect/` | 6.4 |
| Warehouse Stock tab and location capacity meter | `/warehouses/:id` | theme.html#warehouse | `/stock/`, `/location-usage/` | 6.4 |
| Transfers: list (number, warehouses, state) | `/transfers` | list pattern | `GET /stock-transfers/` | 6.6 |
| Transfer form and page (Approve, Dispatch, Cancel; progress timeline; Receive dialog with quantity, place and condition per line; Settle shortage dialog) | `/transfers/new`, `/transfers/:id` | theme.html#requisition | `/stock-transfers/…`, `/stock-transfers/destinations/` | 6.6 |
| In transit, oldest first, by destination | `/transfers/in-transit` | list pattern | `/stock-transfers/in-transit/` | 6.6 |
| Low stock (reorder warnings, acknowledge) | `/reorder-events` | list pattern | `/reorder-events/` | 6.7 |

A document menu entry needs the permission that posts that kind; reading the lists needs `inventory.stock.view`. The scan box is a placeholder until 7.2; Print is the browser's print of the page until the templates of 13.3.

The menu entry and every route above need `inventory.stock.view`; Reverse shows only with `inventory.transaction.reverse`; values show only where the API sends them. The API checks all of it again.
Shared components: `components/QtyInput` (decimal string, unit select, base-unit hint; used from 6.1) and `components/MoneyText` (৳, lakh/crore grouping, Bangla digits). Numbers are formatted as strings, never as floats (`i18n/decimal.ts`).

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| — | | | |

## Transaction types
| Type | Effect | Notes |
|---|---|---|
| OPENING | + on hand | admin only; manual or Excel; once per item+warehouse unless setting allows |
| RECEIPT | + on hand | from supplier/party; GRN (10.3) uses it |
| ISSUE | − on hand (and − reserved when against a reservation) | receiver party required |
| TRANSFER_DISPATCH | − source, + destination's IN_TRANSIT location | |
| TRANSFER_RECEIVE | − IN_TRANSIT, + destination | partial allowed |
| RETURN | + into RETURNED/QUARANTINED, then inspection → STATUS_CHANGE | |
| ADJUSTMENT | ± with reason code | sensitive; approval optional (9.1) |
| AUDIT_ADJUSTMENT | ± from approved physical-audit variance | only from 12.2 |
| STATUS_CHANGE | − from status, + to status, same location | e.g. AVAILABLE → DAMAGED |
| DISPOSAL | − condemned stock | 12.4 |
| REVERSAL | exact negation of a posted transaction | blocked if it would go negative |

## Transfer
```mermaid
stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> APPROVED: approval (optional, 9.1)
  DRAFT --> DISPATCHED
  APPROVED --> DISPATCHED: TRANSFER_DISPATCH
  DISPATCHED --> PARTIALLY_RECEIVED: TRANSFER_RECEIVE
  PARTIALLY_RECEIVED --> RECEIVED
  DISPATCHED --> RECEIVED
  RECEIVED --> CLOSED: discrepancy resolved (write-off LOST or return to source)
  DRAFT --> CANCELLED
  APPROVED --> CANCELLED: releases reservation
  DISPATCHED --> DRAFT: dispatch reversed (nothing received)
```

## As built (5.1, tables and protections only; no API, no screens)
`backend/apps/inventory/`: `models/` (`status.py`, `transaction.py`, `ledger.py`, `guards.py`), `services/defaults.py` (system statuses and reasons per organization), `selectors.py`, `events.py`, `settings_defs.py`, `presence.py`, `seed.py`, migrations `0001_initial` and `0002_ledger_triggers`. Movements and balances are written only by the posting service (below).
- **Statuses** (per organization, `ensure_defaults`): AVAILABLE (counts, issuable), IN_TRANSIT, DAMAGED, QUARANTINED, RETURNED, EXPIRED (count, not issuable), LOST and DISPOSED (do not count), and QUALITY_INSPECTION (CR-102). Each status counts in one **stock state** (`stock_state`): unrestricted, quality inspection, blocked (damaged, quarantined, expired, scrap pending), returns, in transfer; reserved is taken out of the state of the stock it holds. Quality inspection is produced and released by a status change; holding receipts for it is 10.3 (`FUTURE(10.3)`). Organizations add their own (issuable: unrestricted, other stock: blocked). **Adjustment reasons**: COUNT_CORRECTION, FOUND, DAMAGE, THEFT, EXPIRY, DATA_ENTRY_ERROR, OTHER, editable list.
- **Transaction states** DRAFT → POSTED → REVERSED, DRAFT → CANCELLED. Lines and header are built while DRAFT; posting is one save (state, `posted_at`, `total_value`). A POSTED row changes once, to REVERSED with `reversed_by`, in one statement. Lines freeze with their header.
- **Database protection** (tests in `apps/inventory/tests/`): no UPDATE or DELETE of a movement; a POSTED transaction is immutable except the reversal link; a draft only is deleted; CHECKs on balances (`reserved >= 0`, `on_hand >= 0` unless `allow_negative`, `reserved <= on_hand` — with negative stock allowed nothing is reserved — and never negative for a serialized unit). `TRUNCATE` is withheld by privilege (`harden_privileges`, DEPLOY.md).
- **Settings and events**: `inventory.allow_negative_stock` (system, organization, warehouse; default off). Event types `inventory.posted` (rule off by default), `inventory.reversed`, `inventory.negative_stock_warning`.
- **Warehouses**: a warehouse or location holding stock cannot be deactivated (409 `has_stock`, through `warehouses.stock_presence`).

## As built (5.2, the posting service; no API, no screens)
`services/posting.py`: `post_transaction(PostingRequest, actor, idempotency_key)` and `reverse_transaction(txn, actor, reason)`, both returning `PostingResult(transaction, replayed, warnings)`. **The caller checks permission and warehouse scope** (D-056 (1)).

| Refusal | Status, code |
|---|---|
| Badly formed line, fraction of a whole-number unit, missing receiver or reason | 400 `validation_error` |
| Item, unit, location, status or warehouse of another organization | 404 `not_found` |
| Same key, other request | 409 `idempotency_conflict` |
| Reversing something not POSTED, or a reversal | 409 `invalid_state` |
| Not enough available stock | 422 `insufficient_stock` (one detail per short balance) |
| Place blocked, inactive, or in maintenance for incoming stock | 422 `location_not_postable` |
| Arriving item deactivated / not allowed in the warehouse | 422 `item_inactive` / `item_not_allowed` |
| Issue from a status that is not issuable | 422 `status_not_issuable` |
| FIFO: reversing a receipt whose stock was used | 422 `cost_layer_consumed` |
| Over capacity with `inventory.capacity_check = HARD` (SOFT only warns) | 422 `capacity_exceeded` |

- One database transaction; any refusal writes nothing, takes no number and leaves the item unlocked. A deadlock is retried once.
- Line sides per type: OPENING, RECEIPT, RETURN only "to"; ISSUE, DISPOSAL only "from"; transfers and STATUS_CHANGE both (a status change stays in its location); ADJUSTMENT, AUDIT_ADJUSTMENT exactly one.
- The first posting of an item sets `has_movements`, which locks its base unit and tracking mode.
- Every posting is audited (`inventory.transaction.posted`, `.reversed`, `.negative_stock`) and publishes `inventory.posted` / `.reversed` / `.negative_stock_warning` after commit.
- `manage.py ledger_verify` (`make ledger-verify`) compares every balance with the sum of its movements; exit code 1 on a difference.
- Guards: an import-linter contract (no other app imports the ledger models) and `test_single_posting_path.py` (no other file writes movements or balances). Concurrency tests run in separate processes (`backend/tests/concurrency/`).

## As built (5.3, valuation)
`services/valuation.py` (called only by posting); tables `ItemValuation`, `CostLayer`, `CostLayerConsumption`.

| Method | Stock leaving costs | Reversal |
|---|---|---|
| Weighted average (default) | pool value / pool quantity; the last unit takes the remainder | original value; if the pool cannot give it back, the pool is emptied of value |
| FIFO | oldest layers first | the exact layers; a used receipt is 422 `cost_layer_consumed` |
| Specific identification | the average inside its lot / unit (without one: the item's ordinary pool) | as weighted average |

- A **pool** is the item (per warehouse with `valuation.average_scope = WAREHOUSE`). Moves inside a pool change no average.
- Example (CONCEPT §42): 100 at Tk 10 and 100 at Tk 12, issue 150: weighted average Tk 1,650, FIFO Tk 1,600; specific, 100 of the second lot: Tk 1,200.
- `unit_cost` of a line is per entered unit; without it incoming stock takes the current average, else the item's standard cost, else zero.
- Negative stock has no value; the units that later cover it are not valued.
- Method and average scope are locked by the first posting (422 `locked_after_posting`).
- A balance's `value` is the sum of its movements, **not** its worth: worth is on hand x average cost.
- `ledger_verify` also checks balance values, pools against their movements, FIFO layers against their pools, and `reserved` against the active reservations.
- In-transit stock is moved only by its transfer; a status change cannot write stock off (D-068).

## As built (5.4, lots, units, identifiers; D-058)
Models `InventoryLot`, `InventoryUnit`, `InventoryIdentifier`; `services/tracking.py` (inside posting), `units.py` (lots, attach / detach), `identifiers.py`.

| Item tracking | A posting line needs | Refused with |
|---|---|---|
| BULK | no lot, no unit | `not_lot_tracked`, `not_serialized` |
| LOT | one of its lots | `lot_required`, `wrong_item` |
| SERIALIZED | qty 1 and a unit; an incoming line without one creates it (`serial_no` optional) | `serialized_qty`, `unit_required`, `unit_in_stock`, `duplicate_serial` |

- OID `INV-2026-000001`: number series `inventory.unit`, prefix from `inventory.oid_prefix`.
- A unit takes what is inside it when it changes place; what is inside moves alone only after it is detached.
- Posting keeps `current_warehouse`, `current_location`, `status`, `custodian_party` and `acquired_cost`; `last_detected_*` belongs to hardware.
- Every unit and location has an internal barcode. External identifiers are unique per technology while active.

## As built (5.5, read APIs and reversal; D-059)
`/stock/`, `/stock/available/`, `/movements/`, `/items/{id}/bin-card/`, `/transactions/` and `/transactions/{id}/reverse/` (`docs/API.md`). Reads are in `selectors.py`; all start from the caller's warehouses, so totals do not count hidden stock. Values need `inventory.stock.view_value` for the warehouse.

## As built (6.1, opening stock; D-063)
`services/documents/opening.py` (`post_opening`): permission `inventory.opening.post` and warehouse scope (404 outside it), the once rule (422 `already_opened`), cost (400 `cost_required`), lots by number (400 `lot_date_differs`), then `post_transaction()` with type `OPENING`, status AVAILABLE. `POST /opening-stock/` (`docs/API.md`), the screen `/opening-stock` and the import kind `OPENING_STOCK` all call it.
Demo data: `manage.py seed_demo`, then `manage.py seed_demo --only opening_stock` (WH-A). After that the database can no longer be `--reset`.
An existing database gets the new permission on the default roles from `seed_demo` (or `sync_permissions` and the role editor).

## As built (6.2, stock in and stock out documents; D-064)
`services/documents/`: `drafts.py` (create, change, cancel, post; the document row is locked), `stock_in.py` (default or receiving location, lot capture, optional supplier), `stock_out.py` (receiver required), `lots.py` (shared with opening stock). A draft moves and reserves nothing; location status, item policy, capacity (SOFT warns, HARD refuses), tracking and availability are decided by `post_transaction()` at posting, and a refusal leaves the draft unchanged. Events `inventory.received` / `inventory.issued` (rules off by default). API in `docs/API.md`; screens come in 6.4.
- A posted document is corrected by reversing its transaction; it then reads `reversed`.
- FUTURE(9.1) approval, FUTURE(9.4) issue against a requisition, FUTURE(10.3) goods receipt note.

## As built (6.3, returns, adjustments, status changes; D-065)
`services/documents/returns.py` (and `inspect()`), `adjustment.py`, `status_change.py`, on the drafts of 6.2. Returned stock waits as RETURNED or QUARANTINED until inspected; SCRAP_PENDING is a new system status. Adjustment and status change need a reason; `inventory.adjustment_approval` asks for a second person. Event `inventory.adjusted`.

## As built (6.4, document screens)
`/stock-in`, `/stock-out`, `/returns`, `/adjustments`, `/status-changes`: list, draft form (totals: line count, and the total quantity when all lines share a unit), document page with movements, attachments, history, Reverse and browser print (FUTURE 13.3 print templates, 7.2 scanning). Warehouse Stock tab and the location capacity meter.

## As built (6.5, reservations and transfers; D-066)
`services/reservations.py` (reserve, release, expire; hourly task `inventory.expire_reservations`) and `services/transfers.py`. A balance is still written only by `services/posting.py`: `change_reserved()` holds and gives back, and a posting line that names a reservation consumes it. Transfers: dispatch moves source → destination IN_TRANSIT; receive moves IN_TRANSIT → a place of the destination (default: the item's usual place, else RECEIVING) as AVAILABLE or DAMAGED; what is left is written off (ADJUSTMENT, reason THEFT by default) or returned to the location it left. Line quantities come from `StockTransferEvent` rows whose transaction is still POSTED; reversing a transfer transaction (`/transactions/{id}/reverse/`) moves the transfer back, and a dispatch with anything already received, returned or written off cannot be reversed. Events `transfer.dispatched`, `.received`, `.discrepancy` notify the destination's store team. Not yet: several approval steps (9.1), requisition reservations (9.4), gate pass (12.5).

## As built (6.6, transfer screens)
`/transfers`, `/transfers/new`, `/transfers/:id`, `/transfers/in-transit`. A draft is edited in the form until it has been sent once; after a reversed dispatch it is shown read-only and can be dispatched or cancelled.

## As built (6.7, reorder and expiry warnings; D-067)
`services/reorder.py`, `ReorderEvent`, `/reorder-events` (Low stock), daily `inventory.announce_expiring`.

## Open points
- A return is not matched against the issue it came from (quantity or serial): TBD.
- (phase 5 review, D-061) Totals leave out LOST / DISPOSED; a lot is changed only by someone who reaches all its stock.
- `attach` / `detach` can deadlock with a posting that moves the same units; `attach` is not retried.
- The lock order of D-056 (5) also takes the organization share lock and unit rows before warehouses, and the OID number series before the balances.
- `make e2e` posts permanent ledger rows into the database the stack uses.
- Stock is posted by opening stock, stock in, stock out and the reversal; each checks permission and warehouse scope before calling the posting service (D-056).
- The totals row of the enquiry adds quantities of different units (TBD, reports 8.x). An organization's own statuses have no picker yet (TBD).

## As built (CR-101, stock pool and grade; D-089)
Masters `StockPool`, `StockGrade` (one default each per organization, never deleted) and `ItemPool` (an item with no row
may be held in every pool). `services/pools.py` keeps them; `services/dimensions.py` fills what a draft, reservation or
transfer leaves out; `services/posting.py` does the same under its locks and refuses an arrival into a deactivated pool
or grade, or a pool the item is not allowed in (422 `pool_not_allowed`). Stock already there can still leave.
Pool moves (`services/documents/pool_move.py`): same location and status, pool and/or grade differ. Screens show pool and
grade only where more than one is active. Permissions `inventory.pool.move`, `inventory.pool.manage`.
Not built: pool and grade columns in the Excel opening-stock import and in the stock-balance report (both use and add up
across pools).
