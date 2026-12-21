# Audit of phase 6: stock documents and transfers

Date: 2026-12-19 · Prompts 6.1 to 6.8 · Auditor: eight `subphase-auditor` runs + phase-wide checks.
Code audited: `45cf983`. The auditors read code and tests; they did not run suites (`make check` had just passed).

| Prompt | Auditor verdict | Resolution |
|---|---|---|
| 6.1 Opening stock | CLEAN | Nothing to fix |
| 6.2 Stock in and out | GAPS | Fixed |
| 6.3 Returns, adjustments, status changes | GAPS | Fixed |
| 6.4 Screens | GAPS | Fixed |
| 6.5 Reservations and transfers | BUGS | Fixed |
| 6.6 Transfer screens | CLEAN | observation fixed |
| 6.7 Reorder and expiry | GAPS | Fixed |
| 6.8 Manual tests and docs | GAPS | Fixed |

## Audit: 6.1
CLEAN. Every task and acceptance criterion DONE (`services/documents/opening.py`, `imports/entities/inventory.py`, `OpeningStockPage.tsx`, `test_opening.py`, `test_opening_import.py`); value rule DEVIATION-RECORDED (D-063).

## Audit: 6.2
| Item | Status | What is missing |
|---|---|---|
| Services, API, events, validation, acceptance criteria, docs | DONE | |
| Idempotency: same key with another body is 409 on these URLs | PARTIAL | no test |
| Audit rows of create, update, cancel, post | PARTIAL | no test |

## Audit: 6.3
| Item | Status | What is missing |
|---|---|---|
| Services, API, approval, acceptance criteria, docs | DONE | |
| `inventory.adjusted` published | PARTIAL | no test |
| Audit rows of return / adjustment documents | PARTIAL | no test |

## Audit: 6.4
| Item | Status | What is missing |
|---|---|---|
| Screens, states, capacity meter, acceptance criteria, docs | DONE | |
| Draft form totals | PARTIAL | line count only |
| Print: `FUTURE(13.3)` at the extension point | PARTIAL | comment missing |

## Audit: 6.5
| Item | Status | What is missing |
|---|---|---|
| Reservations, transfers, scope, acceptance criteria, migration | DONE | |
| Draft again after a reversed dispatch: PATCH with lines | BROKEN | `ProtectedError`, a 500 |
| Lock order of a reversal against receive / resolve | PARTIAL | transfer locked after the balances: can deadlock |
| Transfer events | PARTIAL | no test |
| 404 / 400 for PATCH and cancel | PARTIAL | no test |
| `modules/inventory.md` state diagram, DATABASE.md in-transit row | PARTIAL | out of date |

## Audit: 6.6
CLEAN. Observations: no Approve button for a user who may approve but not write a draft.

## Audit: 6.7
| Item | Status | What is missing |
|---|---|---|
| Events, rules, API, screen, scenario, acceptance criteria | DONE | |
| TODO rows and `FUTURE(6.7)` markers | PARTIAL | stale |
| F1 named users on the two new rules are dropped | finding | no event permission |
| F2 a repeated expiry run sends the digest twice | finding | not idempotent |
| F3 evaluation runs in the request after commit; F4 no in-charge means no mail at all; F5 a changed reorder point acts at the next movement | observations | accepted (D-067 covers F3 and F5) |

## Audit: 6.8
| Item | Status | What is missing |
|---|---|---|
| Test cases, cited names, TC-SCOPE-03, API.md, openapi.yaml | DONE | |
| `modules/inventory.md`, one code comment, two indexes in DATABASE.md | PARTIAL | drift |

## Phase-wide checks
- Secrets and debug output since `phase-5`: none (the only `print` is an e2e shell script's output line).
- Migrations since `phase-5`: five added, none edited. `inventory` 0013 → 0009 → 0013 ran on a scratch copy of the dev database; `make migrate-check` OK.
- Isolation and authorization matrices list every new route.

## Resolution
| Finding | Fix | Test (failed before the fix unless noted) |
|---|---|---|
| 6.5 PATCH after a reversed dispatch is a 500 | 409 once lines have history; the page shows such a draft read-only | `test_a_draft_again_after_a_reversal_refuses_new_lines_cleanly`, `transfers.test.tsx` "does not offer to edit a draft that was already sent once" |
| 6.5 lock order | a reversal locks the transfer first (`on_reversal(..., lock=)`) | `test_a_reversal_locks_the_transfer_before_any_balance` |
| 6.5 events, PATCH / cancel 404 and 400 | tests only | `test_the_three_transfer_events_are_published`, `test_changing_and_cancelling_out_of_reach` (passed at once) |
| 6.6 no Approve without create | Approve on the draft page | `transfers.test.tsx` "offers Approve on a draft…" |
| 6.7 F1 named users dropped | `permission="inventory.stock.view"` on both events | `test_a_person_named_in_the_rule_is_mailed_if_they_see_the_stock` |
| 6.7 F2 digest twice | one per warehouse per day (cache key) | `test_a_second_run_of_the_same_day_sends_nothing_more` |
| 6.2, 6.3 audit rows, `inventory.adjusted`, 409 | tests only | `test_every_change_of_a_document_is_audited`, `test_the_same_key_with_another_body_is_409`, `test_an_adjustment_announces_itself_and_its_changes_are_audited` (passed at once) |
| 6.4 totals, `FUTURE(13.3)` | total quantity; comment | `documents.test.tsx` "draft totals" |
| 6.7, 6.8 drift | docs, TODO rows, stale `FUTURE` markers; the "below reorder point" stock filter moved to 8.5 | none |

Not changed: 6.7 F3 to F5 (accepted). DEFERRED: none. Older inventory events still ignore named users (they declare no permission), as before phase 6.

Verdict: **CLEAN**. `make check` (2429 backend, 246 frontend), Playwright 69 passed, `ledger_verify` and `migrate-check` OK.
The prompt 6.2 and 6.3 gaps are one commit each; fixes of 6.5 and 6.6 share a screen and are one commit.
