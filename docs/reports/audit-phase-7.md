# Audit: Phase 7 (barcode, QR and scanning)

Date 2026-12-19. Each prompt was checked by a read-only `subphase-auditor` agent (code reading only). Fixes follow,
each with a test.

## First verdicts

| Prompt | Verdict | Findings |
|---|---|---|
| 7.1 labels | GAPS | stale `FUTURE(7.1)` notes on location barcodes; missing 400/403/404 cases for preview, template PATCH, print jobs, a unit outside the scope |
| 7.2 scan components | GAPS | a failed beep stopped the scan queue; a code whose target is gone answered 500; a deactivated item still resolved by SKU; no transfer round-trip test |
| 7.3 policies | BUGS | with barcode **and** QR required, either one was enough; an RFID identifier counted as proof; stale `FUTURE(7.3)` notes |
| 7.4 mass scan, PWA | BUGS | an expired session stayed listed and could not be discarded; only `post` took an `Idempotency-Key`; reserved units showed as valid; rows that can never post could be saved; service worker cache grew without limit; some controls under 44 px; thin mass stock-in API tests |
| 7.5 manual tests | GAPS | TC rows missing for several rules; run log left out TC-SCN-05; module doc "Open points" and paths; no isolation suite |

Everything else in the five checklists was DONE. Not findings to fix: scanning counts in the line's chosen unit
(the unit is visible on the line); the transit write-off is not asked for a scan (goods that are gone cannot be
scanned, D-071); `REQUIRED` accepts a typed code marked as scanned (D-071).

## Fixes (2026-12-19)

| Finding | Fix | Test |
|---|---|---|
| Both technologies required, one was enough | every required technology needs its own code | `test_two_required_technologies_need_both` |
| RFID identifier as proof | only barcode and QR identifiers count | `test_an_identifier_of_another_technology_is_no_proof` |
| Expired session stuck | left out of the list, can be discarded, screen says so | `test_an_expired_session_leaves_the_list_and_can_be_thrown_away` |
| Changes without `Idempotency-Key` | every session change takes one | `test_every_change_needs_a_key_and_a_retry_adds_nothing` |
| Reserved unit shown valid | listed as reserved (one query for the whole list) | `test_a_reserved_unit_is_not_shown_as_valid`, 500-unit timing test |
| Unpostable rows saved | refused when the row is changed | `test_a_row_that_could_never_post_is_not_saved` |
| Deleted target 500, inactive SKU | 404 | `test_an_inactive_item_or_a_code_left_without_its_target_is_not_found` |
| Scan queue stops after an error | queue carries on | `ScanInput.test.tsx` |
| Cache growth, small controls, `FUTURE` marker | cache capped, 44 px, `FUTURE(backlog)` | build and e2e |
| Missing API, policy, transfer and isolation tests | added | `test_labels.py`, `test_sessions.py`, `test_policies.py`, `test_transfers.py`, `test_isolation.py` |
| Stale `FUTURE(7.x)` notes, docs, TC rows | corrected | — |

One commit holds all the fixes (the prompts share files). Left as they are: serials go to the first row's item (D-072);
no Vitest of its own for the Policies page (the e2e spec covers it). Noticed: after a refused first post, what is typed
into the form in the moment before the draft's own page loads is lost; the e2e spec now waits for that page.

## Checks after the fixes
`make check` OK (2543 + 1 timing backend, 256 frontend); `make e2e` 76 passed, then `policies-phase7` (2 tests) passed
after its wait was added; `make migrate-check` OK; `ledger_verify` OK.

**Final verdict: CLEAN**
