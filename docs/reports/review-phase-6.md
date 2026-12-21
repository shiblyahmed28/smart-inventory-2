# Review of phase 6

Date: 2026-12-19 · Reviewer: `phase-reviewer` · Range: `phase-5..5ae0777` (code read only).

## First pass: FAIL
| # | Finding | Severity |
|---|---|---|
| B1 | `receive`, `resolve_discrepancy` and `dispatch` record a replayed posting a second time: the transfer stops matching the ledger | blocker |
| S1 | Ordinary documents can change in-transit stock, leaving a transfer stuck | should fix |
| S2 | A status change to LOST / DISPOSED is a write-off without the adjustment permission or second person | should fix |
| S3 | Someone who edited an adjustment draft earlier can still post it after another edit | should fix |
| S4 | `ledger_verify` does not check `reserved` against the active reservations | should fix |
| N1 | Reorder evaluation runs in the request after commit | nice to have |
| N2 | The in-transit list runs two queries per open transfer and has no paging | nice to have |
| N3 | "A document releases its own reservation" is checked in a view | nice to have |
| N4 | An opening-stock import check holds the warehouse's opening lock for its whole run | nice to have |
| N5 | The import-linter exception is wider than needed | nice to have |
| N6 | A RETURN settlement by the destination puts stock into the source without source scope (as documented) | nice to have |
| N7 | Transfer creators see every warehouse as a destination (intended) | nice to have |

## Fixes (D-068)
| # | Fix | Test (failed before the fix) |
|---|---|---|
| B1 | replayed postings are not recorded again; a reversed dispatch is not replayed | `test_a_replayed_posting_is_not_recorded_on_the_transfer_twice`, `test_an_old_dispatch_key_does_not_send_a_reversed_transfer_again` |
| S1 | documents and opening stock refuse the in-transit place and status | `test_in_transit_stock_is_moved_only_by_its_transfer` , `test_opening_stock_is_not_put_in_transit` |
| S2 | status changes only between statuses that count as stock | `test_a_status_change_cannot_write_stock_off` |
| S3 | every past editor is refused, from the audit trail | `test_whoever_ever_edited_an_adjustment_cannot_be_its_second_person` |
| S4 | `ledger_verify` has a RESERVED check; the property test now reserves through the service | `test_ledger_verify_compares_reserved_with_the_reservations` |

N1 to N7 are not changed (N6, N7 are intended behaviour).
