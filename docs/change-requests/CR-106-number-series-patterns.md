# SI-CR-06: Number series with custom patterns and Bangla digits

> **Apply in the Smart Inventory repo, not in BR.** Copy this file to the Smart Inventory repo as `docs/change-requests/CR-106.md` and run it with `/change-request` (Claude Code) or paste: *"Execute docs/change-requests/CR-106.md exactly. Follow AGENTS.md."* It is generic product work that BR needs (see BR `docs/DECISIONS.md`).

| Field | Value |
|---|---|
| Requested by | BR P-Way MMS edition (Shibly) |
| Date | 2026-12-17 |
| Status | done |
| When | Any time. |
| Area | settings_registry NumberSeries |

## Request
Document numbers follow organisation patterns, e.g. `REQ/{YYYY}/{MM}/{DD}/{####}` and government file numbers `৫৪.০১.০০০০.২০৭.৫৩.{###}.{YY}`, optionally rendered with Bangla digits, unique under concurrency, resettable per year/month.

## Impact analysis (the agent fills this in before writing code)
| Area | Affected | Detail |
|---|---|---|
| Modules | yes | settings_registry (number series) |
| Database / migrations | yes | `NumberSeries` gets `reset`, `warehouse_id`, `digits`, and a period key replacing fiscal year in the unique constraint; data migration keeps every counter |
| API endpoints | yes | Number-series create / update take the new fields and tokens |
| Screens | yes | Number-series admin form and preview; document numbers shown in Bangla digits where the series says so |
| Tests | yes | 100 parallel allocations, resets (month, year, never), per warehouse, Bangla rendering, old patterns unchanged, rollback leaves no gap |
| Docs to update | yes | DATABASE, API, modules/settings_registry, DECISIONS, TODO, CHANGELOG |

**Risk:** medium, because a wrong migration or reset rule would repeat a document number. **Effort:** M

**Already supported, partly:** row-locked gap-free allocation (tested with 20 threads), `{PREFIX}`, `{FY}`, `{YYYY}`, `{SEQ:n}`, yearly reset by fiscal year.
**Missing:** `{YY}`, `{MM}`, `{DD}`, `{####}`, monthly and never reset, per-warehouse series, Bangla digits, Bangla literal text in a pattern.

**Assumptions:** `{####}` is another spelling of `{SEQ:4}`; yearly means fiscal year (AGENTS invariant 15) and `{YYYY}` keeps meaning the fiscal year's start year when reset is yearly, the calendar year when monthly; a pattern must hold enough date tokens to stay unique for its reset; numbers are stored in Latin digits.

## Task
1. Pattern tokens `{YYYY} {YY} {MM} {DD} {#…}` + literal text; reset policy (never/yearly/monthly); per-warehouse series option; `digits: latin|bangla` for display (stored canonical latin).
2. Concurrency-safe allocation (row lock / sequence).

First check whether the product already does this. If it does, only add the missing tests and record "already supported" in this file.

## Acceptance criteria
- [x] 100 parallel allocations → no duplicates (test)
- [x] Bangla rendering test
- [x] All existing tests pass; new tests cover every new behaviour
- [x] Migrations added, none edited; docs updated per the SI AGENTS.md matrix

## Approval
- [x] Approved by Shibly (2026-12-20)

## Done notes (2026-12-20, v1.1.0)
Branch `cr/106-number-series-patterns`. Evidence: `test_number_patterns.py` (100 parallel allocations, shared and per
warehouse; Bangla rendering), backend suite 2924 passed + 2 timing, frontend vitest 296, `make schema`, and a
Playwright walk of the numbering screen (en/bn, four themes, 360 px, empty and error states, Bangla digits on the
transfers list). Requisition note and report exports in Bangla digits were not opened by hand.
