# Phase 9 audit

Started 2026-12-20 on `3e5b75b`. One subphase-auditor per prompt; findings are appended as they arrive.

## Phase-wide checks
- Isolation harness and authorization matrix: `tests/authz` requires every route (`test_every_route_is_in_the_table`);
  passed in `make check`.
- i18n parity: OK in `make check`.
- No `print` or `console.log` in the phase's code; secrets scan runs in pre-commit and passed on each commit.
- Migrations: `workflow.0001`-`0004` and `masterdata.0004` are schema operations only (reversible); `make migrate-check` OK.
- `make ledger-verify`: OK after 9.6.

## 9.3 Requisitions and entitlements — auditor verdict: GAPS
All items DONE (or DEVIATION-RECORDED, D-081) with tests, except:
- [x] T4c PARTIAL: no test of the `requisition.submitted` and `requisition.rejected` events.
- [x] T1b PARTIAL: required-by date is on the header only (`apps/workflow/models.py:168`), not recorded as a decision.
- [x] Note: entitlement use is placed in a period by the line's last issue date (`services/entitlements.py:136`), so a
  line issued across two periods counts wholly in the later one.

## 9.2 Approval screens — auditor verdict: GAPS
All items DONE with tests, except:
- [x] AC2 PARTIAL: `e2e/approvals-phase9.spec.ts` never switches the four themes.
- [x] AC4 PARTIAL: `GET /approvals/document/` answers for any `warehouse` id, without a scope check (should be 404);
  no 403, out-of-scope or other-organization test.
- [x] Note: the chain on/off switch (`ChainsPage.tsx:63-69`) fails silently when refused.

## 9.4 Reserve, issue, collection, handover — auditor verdict: GAPS (nothing broken)
All items DONE (or DEVIATION-RECORDED, D-082) with tests, except:
- [x] Endpoint tests missing: collection-slot DELETE out of scope / other organization; slot list other organization;
  handover confirmed with an attachment, and with an unknown attachment (404).
- [x] The slot list is deliberately not warehouse-scoped, without a decision entry.
- [x] Docs: stale planned row in DATABASE.md (~line 161); `workflow.reservation_expiry_days` listed twice in
  settings_registry.md (~line 93).

## 9.5 Requisition screens — auditor verdict: GAPS (nothing broken)
All four acceptance criteria met. Open:
- [x] No other-organization test for `POST /requisitions/{id}/quantities/`.
- [x] No test of the dashboard KPI `pending_approvals` counting requisitions.
- [x] Store queue: collection-times section has no loading/error state; page not checked at 360 px.
- [x] Issue page shows a 404 as a generic load error.
- [x] Handover code input drops Bangla digits (`RequisitionPage.tsx:516`).
- [x] Note: requisitions submitted before `dc53c2f` have `approved_base_qty = 0` and would approve nothing.

## 9.1 Approval engine — auditor verdict: GAPS (no bugs)
All acceptance criteria met. Open:
- [x] No test of `workflow.reresolve_approvers`.
- [x] No test of the `category_ids` and `org_unit_ids` chain conditions.
- [x] BPMN extension marker is not in the `# FUTURE(<id>):` form (`apps/workflow/models.py:5`).
- [x] No test asserts the audit rows of an approval, a delegation or a chain.

## 9.7 Manual tests and docs — auditor verdict: GAPS (openapi.yaml identical to a fresh export; all cited tests exist)
- [x] MANUALS: demo rows 6-7 wording/order note; seed summary does not mention the demo entitlement.
- [x] MANUALS: no test case for approver out of scope, other organization, issue reversal, requisition reports, store
  queue at 360 px / themes, concurrent approve (rule 4).
- [x] API.md: stale "Workflow (later)" row (~131) and approve/reject example (~25).
- [x] DATABASE.md: stale planned requisition row; uneven table cells; columns of requisitions missing.
- [x] workflow.md: stale entities list and "arrive with 9.4/9.5" line; "Open points: none" although TBDs exist.
- [x] Stale `FUTURE(9.4)` comments (`reservations.py:3`, `stock_out.py:2`). CHANGELOG order.

_Correction from the phase review: `inventory.0015` is a data migration, not a schema one; its rollback is now
guarded by `inventory.0016`._

## Fixes (2026-12-20)
- Real bugs, each with a test that failed first: write-off of a container left contents open; hand-over left the unit's
  custodian; write-off approval took locks against the posting order. Also: entitlement use across periods and the
  unscoped `/approvals/document/`.
- Missing tests and screen states added; docs and stale markers corrected; choices recorded in D-084.
- Not changed: requisitions submitted between 9.3 and 9.5 would approve nothing (development databases only, phase 9 is
  unreleased); the chain switch's error message has no test.

## Final verdict: CLEAN
`make check` (2879 passed), browser suite (97 passed, 10 skipped: the demo story, run separately, 10/10 before these
fixes), `make migrate-check` and `make ledger-verify` green.
