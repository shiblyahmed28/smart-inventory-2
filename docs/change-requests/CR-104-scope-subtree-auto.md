# SI-CR-04: Role scope by org-unit subtree with auto-include

> **Apply in the Smart Inventory repo, not in BR.** Copy this file to the Smart Inventory repo as `docs/change-requests/CR-104.md` and run it with `/change-request` (Claude Code) or paste: *"Execute docs/change-requests/CR-104.md exactly. Follow AGENTS.md."* It is generic product work that BR needs (see BR `docs/DECISIONS.md`).

| Field | Value |
|---|---|
| Requested by | BR P-Way MMS edition (Shibly) |
| Date | 2026-12-17 |
| Status | done |
| When | If not already provided by SI phase 1/2 — verify first. |
| Area | rbac, effective_scope |

## Request
A role's warehouse scope can be 'all warehouses under org unit X', automatically including warehouses created later, plus explicit extra/excluded warehouses.

## Impact analysis (the agent fills this in before writing code)
| Area | Affected | Detail |
|---|---|---|
| Modules | yes | rbac (assignment model, scope resolution, grant guard) |
| Database / migrations | yes | `RoleAssignmentWarehouse.excluded` flag (or a second table); extras and exclusions allowed with unit scope |
| API endpoints | yes | Role assignment create / update take `extra_warehouses` and `excluded_warehouses` |
| Screens | yes | Assignment editor: two pickers when the scope is an organization unit |
| Tests | yes | New warehouse under the subtree; excluded never visible (list, detail, report, export); can't-grant guard; cache invalidation; other organization |
| Docs to update | yes | modules/rbac, DATABASE, API, DECISIONS, TODO, CHANGELOG |

**Risk:** medium, because it changes `effective_scope()` (AGENTS invariant 12). **Effort:** S / M

**Already supported, partly:** unit scope already includes the whole subtree and warehouses added later, and the cache is invalidated on warehouse and unit changes (D-051). **Missing:** extra and excluded warehouses on one assignment.

**Assumption:** an exclusion applies to its own assignment only. Another assignment of the same person can still reach the warehouse, because scopes add up (D-008). "Excluded never visible" is true for that assignment.

## Task
1. Verify current behaviour; if supported, only add tests.
2. Otherwise: scope mode `SUBTREE(org_unit, include_new=True)` + `extra`/`exclude` lists in role assignment; `effective_scope()` resolves it; cache invalidation on org-unit tree changes.

First check whether the product already does this. If it does, only add the missing tests and record "already supported" in this file.

## Acceptance criteria
- [x] New warehouse under the subtree is visible without editing the role (test)
- [x] Excluded warehouse never visible (test)
- [x] All existing tests pass; new tests cover every new behaviour
- [x] Migrations added, none edited; docs updated per the SI AGENTS.md matrix

## Approval
- [x] Approved by Shibly (2026-12-20)

## Done notes (2026-12-20, v1.1.1)
Branch `cr/104-scope-subtree-auto`. Already there before: subtree scope including later warehouses. Added: extra and
excluded warehouses (`test_scope_exclusions.py`). Fixed on the way: a warehouse permission is no longer accepted by the
warehouse's unit when the scope's warehouse list leaves it out; the user page's role table scrolls at 360 px.
Limits: an exclusion holds for its assignment only; records kept by unit (audit history, unit requisitions) stay
visible by unit (docs/modules/rbac.md). The assignment dialog only creates; lists are changed through the API.
