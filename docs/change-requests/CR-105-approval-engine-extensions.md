# SI-CR-05: Approval engine: resolvers, thresholds, overrides, optional first step

> **Apply in the Smart Inventory repo, not in BR.** Copy this file to the Smart Inventory repo as `docs/change-requests/CR-105.md` and run it with `/change-request` (Claude Code) or paste: *"Execute docs/change-requests/CR-105.md exactly. Follow AGENTS.md."* It is generic product work that BR needs (see BR `docs/DECISIONS.md`).

| Field | Value |
|---|---|
| Requested by | BR P-Way MMS edition (Shibly) |
| Date | 2026-12-17 |
| Status | done |
| When | Verify against SI phase 9 (workflow); extend if missing. |
| Area | workflow/approvals |

## Request
Approval chains per document type with steps resolved at runtime by **pluggable resolvers**, tier thresholds by quantity or value, per-warehouse overrides, and an optional first step that can be switched on/off per warehouse and transaction type.

## Impact analysis (the agent fills this in before writing code)
| Area | Affected | Detail |
|---|---|---|
| Modules | yes | workflow (engine, design, registry, settings); inventory and workflow document types |
| Database / migrations | yes | `ApprovalStep.resolver`, `min_amount`, `min_qty_factor`; an optional-first-step flag and its per-warehouse, per-type setting |
| API endpoints | yes | Chain create / update / preview take the new step fields; a resolver list for the designer |
| Screens | yes | Chain designer: resolver, thresholds, optional step |
| Tests | yes | Resolver registered from another app; threshold selects steps; warehouse override wins; optional step on / off; child document helper |
| Docs to update | yes | modules/workflow, DATABASE, API, settings_registry, DECISIONS, TODO, CHANGELOG |

**Risk:** medium, because it extends a working engine; existing chains must behave as before. **Effort:** M

**Already supported:**
| Asked | Today (9.1) |
|---|---|
| chains per document type, tier by value | yes (`priority`, `min_value`) |
| per-warehouse override | yes (`warehouse_ids` condition with a lower `priority`); add the test |
| any one of N / all of N | yes (`ANY_ONE`, `ALL_REQUIRED`, plus `MIN_N_OF_M`) |
| approver inbox across types | yes (`/approvals/inbox/`); add the test |
| pluggable resolvers | **missing** (four fixed sources) |
| thresholds per step, by quantity | **missing** |
| optional first step per warehouse and type | **missing** |
| child document helper | **missing** |

**Assumptions:** `min_qty_factor` compares the requested quantity with the item's `max_qty` (else reorder quantity) in that warehouse, and applies when neither is set. The BR wording "chain from settings" is met by the existing chain tables, not by a second definition in settings. No document type splits today, so the split helper ships with a test only.

## Task
1. Resolver registry: `register_resolver(code, fn(document) -> list[user])` so editions add their own (BR adds office_in_charge, sub_division, division, zone).
2. Chain definition = list of steps `{resolver, min_amount?, min_qty_factor?}` from settings per document type, with per-warehouse override.
3. 'Any one of N' and 'all of N' step modes.
4. Document splitting support: a document can spawn a child document for lines needing a different chain (API helper).
5. Approver inbox API across document types.

First check whether the product already does this. If it does, only add the missing tests and record "already supported" in this file.

## Acceptance criteria
- [x] Custom resolver registered from another app is used (test)
- [x] Threshold selects the right chain (test)
- [x] Per-warehouse override wins (test)
- [x] All existing tests pass; new tests cover every new behaviour
- [x] Migrations added, none edited; docs updated per the SI AGENTS.md matrix

## Approval
- [x] Approved by Shibly (2026-12-20)

## Done notes (2026-12-20, v1.1.3)
Already there: chains per type with value tiers, per-warehouse override by condition, any-one / all-of-N, the inbox
across types (tests added for the last three). Added: resolver registry, per-step value and quantity thresholds, the
optional first step per warehouse and type, the child-document helper (D-088). Tests:
`apps/inventory/tests/test_approval_rules.py`. No resolver ships with the product, so the designer's "Chosen by"
list only appears once an edition registers one (not seen in the browser). A quantity threshold is per item: the
largest share among the items, an item's lines added up.
