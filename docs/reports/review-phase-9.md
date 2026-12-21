# Phase 9 review (phase-reviewer, 2026-12-20, `4a23783..0432754`)

**Verdict: FAIL** (1 blocker, 5 should-fix, 6 nice-to-have). Fixes and re-review are recorded below.

## Blockers
- **B1** Reversing a requisition issue locked balances before the requisition; every other path locks the requisition
  first, so an issue and a reversal of one requisition could deadlock (`services/fulfilment.py`, `on_reversal` without
  `lock=`).

## Should fix
- **S1** No database CHECKs on requisition line quantities (approved, issued, returned).
- **S2** `issue()` reserved picked places before checking they belong to the requisition's store (stock of another
  warehouse could be probed by 422 versus 404).
- **S3** Chain condition `org_unit_ids` matched the requester's own unit, not the unit the requisition is for.
- **S4** Reverse of `inventory.0015` would delete auto-approved transfer approvals too.
- **S5** `design.ensure_defaults` could create two default chains at once.

## Nice to have
N1 requester sees the held locations of a store outside their scope; N2 `set_approved` does not re-check the approver's
scope; N3 expiry and holding jobs run for deactivated organizations and lock fully held requisitions; N4 a reversal
reopens a requisition with its old expiry; N5 handover accepts an older attachment; N6 `RequisitionPage.tsx` is long.

## Fixes (2026-12-20)
- B1: `on_reversal` now locks the requisition first (`test_reversing_an_issue_locks_the_requisition_before_the_balances`).
- S1: CHECKs `wf_line_approved/issued/returned` (workflow.0005). S2: picked places are checked before anything is held.
  S3: the unit condition uses the unit the document is for. S4: inventory.0016 guards the rollback of 0015.
  S5: advisory lock around the built-in chain. Each with a test that failed first (S4's was written with the fix).
- N1 held places are shown only to who works with that store; N2 lowering quantities re-checks the right to approve;
  N3 (part) deactivated organizations are skipped by expiry and holding; N4 a reversed issue gets a new expiry.
- Left: N3 (holding job still locks fully held requisitions), N5, N6 (TODO.md).

## Re-review: PASS WITH FIXES, then fixed
B1, S1–S5, N1, N2 and N4 confirmed resolved (N3 in part). One new finding: the rollback marker of `inventory.0016` was
not removed on migrating forward again, which would have broken those approvals' pages. Fixed (`unmark`, with a test);
a redundant import removed. After that: `make check` (2888 backend, 291 frontend), browser suite 97 passed / 10 skipped,
`make migrate-check` and `ledger_verify` green.
