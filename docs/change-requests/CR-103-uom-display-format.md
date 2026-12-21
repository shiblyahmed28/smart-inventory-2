# SI-CR-03: Unit display formats (feet-inches)

> **Apply in the Smart Inventory repo, not in BR.** Copy this file to the Smart Inventory repo as `docs/change-requests/CR-103.md` and run it with `/change-request` (Claude Code) or paste: *"Execute docs/change-requests/CR-103.md exactly. Follow AGENTS.md."* It is generic product work that BR needs (see BR `docs/DECISIONS.md`).

| Field | Value |
|---|---|
| Requested by | BR P-Way MMS edition (Shibly) |
| Date | 2026-12-17 |
| Status | done |
| When | Any time after master data. |
| Area | masterdata UOM, quantity inputs, reports |

## Request
Some units are stored as decimals but entered and printed in a compound format — rails in running **feet-inches** (`712′-6″`).

## Impact analysis (the agent fills this in before writing code)
| Area | Affected | Detail |
|---|---|---|
| Modules | yes | masterdata (UOM), shared quantity input and formatter, analytics report rendering, imports, requisition note |
| Database / migrations | yes | `UOM.display_format` (`decimal` default, `ft-in`) |
| API endpoints | yes | UOM CRUD takes and returns the field; rows that carry a unit code also carry its format. Stored and sent quantities stay decimals |
| Screens | yes | UOM form; `QtyInput` and every quantity column |
| Tests | yes | Parse / format round trips (backend and frontend, same cases), input, PDF and Excel rendering |
| Docs to update | yes | DATABASE, API, modules/masterdata, DECISIONS, MANUALS, TODO, CHANGELOG |

**Risk:** medium, because many tables and exports show quantities and a missed one shows plain decimals. **Effort:** M

**Already supported:** no.

**Assumptions:** the stored number is in feet; `712-6` means 712 feet 6 inches; inches may be decimal (`712′-6.5″`); a value that does not fit six decimals is rounded half up and may differ by under 0.001 mm; Excel keeps the numeric value in a cell and adds the ft-in text, so sums still work.

## Task
1. `UnitOfMeasure.display_format` (`decimal` default, `ft-in`).
2. Shared parse/format helpers (backend + frontend) accepting `712'-6"`, `712-6`, `712.5`; output `712′-6″` (Bangla digits in Bangla).
3. Quantity inputs, tables, PDFs and Excel use the formatter.

First check whether the product already does this. If it does, only add the missing tests and record "already supported" in this file.

## Acceptance criteria
- [x] Round-trip tests for parse/format
- [x] Quantity input accepts ft-in for such units
- [x] All existing tests pass; new tests cover every new behaviour
- [x] Migrations added, none edited; docs updated per the SI AGENTS.md matrix

## Approval
- [x] Approved by Shibly (2026-12-20)

## Done notes (2026-12-20, v1.1.2)
Not supported before. Added as described in docs/modules/masterdata.md and D-087. Quantity boxes that accept
feet-inches: opening stock and stock documents, transfer receipt, inspection, requisition form, approval adjustment,
issue and custody actions. Still decimal only: item policy limits, mass stock in, entitlement rules, conversion
factors, import files, CSV exports and totals that may mix units.
