# SI-CR-02: Six stock states

> **Apply in the Smart Inventory repo, not in BR.** Copy this file to the Smart Inventory repo as `docs/change-requests/CR-102.md` and run it with `/change-request` (Claude Code) or paste: *"Execute docs/change-requests/CR-102.md exactly. Follow AGENTS.md."* It is generic product work that BR needs (see BR `docs/DECISIONS.md`).

| Field | Value |
|---|---|
| Requested by | BR P-Way MMS edition (Shibly) |
| Date | 2026-12-17 |
| Status | approved |
| When | With CR-01 or right after. |
| Area | balances, reservations, transfers, quality inspection |

## Request
Stock quantities must be reported in six states: **unrestricted, reserved, quality inspection, blocked, returns, in transfer** (as in SAP-style reports and BR's pilot current-stock report).

## Impact analysis (the agent fills this in before writing code)
| Area | Affected | Detail |
|---|---|---|
| Modules | yes | inventory (statuses, stock enquiry, stock balance report, status change), analytics |
| Database / migrations | yes | `InventoryStatus.stock_state` (which state a status counts in) with a data migration; a system status `QUALITY_INSPECTION` per organization. No new balance columns: the six figures are computed from balances |
| API endpoints | yes | Stock enquiry and stock balance report return the six quantities; status master takes `stock_state` |
| Screens | yes | Six columns (or a breakdown row) on stock enquiry and the report, loading / empty / error states, both languages, 360 px |
| Tests | yes | One produce-and-release test per state; property test sum of states = on hand; report export |
| Docs to update | yes | DATABASE, API, modules/inventory, MANUALS, DECISIONS, TODO, CHANGELOG |

**Risk:** medium, because reports and availability figures change meaning; the ledger itself does not. **Effort:** M

**Already supported, partly:**
| State | Today |
|---|---|
| unrestricted | on hand in an issuable status, less reserved |
| reserved | `InventoryBalance.reserved` (6.5) |
| in transfer | `IN_TRANSIT` stock at the destination after dispatch (6.5) |
| blocked | `DAMAGED`, `QUARANTINED`, `EXPIRED`, `SCRAP_PENDING`, through status change (6.3) |
| returns | `RETURNED` until inspected (6.3) |
| quality inspection | **missing**: stock in always arrives `AVAILABLE` |

**Plan for quality inspection:** the new status is produced and released by the existing status change document, and returns inspection is unchanged. Holding *receipts* for inspection is prompt 10.3 (goods receipt), which is not built here; a `FUTURE(10.3)` comment marks the point.

**Assumptions:** a return placed in `QUARANTINED` counts as blocked; `LOST` and `DISPOSED` are in no state (not stock). The six states add up to on hand, with reserved taken out of unrestricted.

## Task
1. Make sure balances (or a balance view) expose the six quantities per stock line; reserved from reservations, in transfer from dispatched-not-received transfers, QI from receipts awaiting inspection, blocked from damage/quarantine moves, returns from return receipts pending put-back.
2. State-change postings (to/from blocked, QI, returns) through posting with movement types.
3. Current stock API/report columns for all six; available = unrestricted only.

First check whether the product already does this. If it does, only add the missing tests and record "already supported" in this file.

## Acceptance criteria
- [ ] Each state can be produced and released by a document (tests)
- [ ] Sum of states = on-hand (property test)
- [ ] All existing tests pass; new tests cover every new behaviour
- [ ] Migrations added, none edited; docs updated per the SI AGENTS.md matrix

## Approval
- [x] Approved by Shibly (2026-12-20)

## Result (2026-12-21)
Built (D-090). Each state is produced and released by a document, and the sum of states equals on hand, in
`apps/inventory/tests/test_stock_states.py` (status change for quality inspection and blocked, return and inspection,
transfer approval, cancel, dispatch and receipt, and a property test). Migrations `inventory.0021`-`0023`, none edited.
Left out: holding goods receipts for inspection (10.3); a screen to add an organization's own statuses (none exists).
