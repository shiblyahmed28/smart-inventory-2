# Review of phase 3: master data and Excel import

Date: 2026-12-18 · Reviewer: `phase-reviewer` agent (read-only; greps and reading, no suite run) · Scope: 3.1 to 3.6 plus the audit fixes.

**First verdict: FAIL** (two blockers in the 3.5 import / export path). Both were reproduced with a failing test before any
fix. **After the fixes below: PASS** (re-run of `make check`, `make e2e`, `make migrate-check`, see the end).

## Blockers
| # | Finding | Evidence | Fix |
|---|---|---|---|
| B1 | **Formula injection and a broken round trip.** openpyxl stores a string that starts with `=` as a formula, so a supplier named `=HYPERLINK(...)` was exported as a live formula (Excel would run it) and read back as empty. `workbook.py` `build_export`, error-file sheets. | `test_text_that_looks_like_a_formula_stays_text_and_round_trips` failed (`data_type 'f'`) | `_append()` keeps any cell starting with `= + - @ TAB CR` as text with a quote prefix; tests for the export and the error file |
| B2 | **One over-long or out-of-range cell failed the whole job.** `_run_rows` did not catch `DataError`; a 31-character phone or a cost of `1e15` marked the job FAILED and showed the raw Postgres text. | `test_one_overlong_or_out_of_range_cell_is_a_row_error_not_a_failed_job` and `test_an_out_of_range_cost_is_a_cell_error` failed (`DataError: value too long for type character varying(30)`, `numeric field overflow`) | `DataError` is a row error (`value_too_large`, English and Bangla); PER_ROW now holds up |

## Should fix (all done except S4)
| # | Finding | Fix |
|---|---|---|
| S1 | A commit could run twice (acks-late redelivery): rows without a SKU would be created again. | `ImportJob.started_at` (migration `imports/0002_job_started_at`), claimed under a row lock; a second delivery marks the job FAILED as interrupted and writes nothing. Tests: `TestRepeatedDelivery` |
| S2 | Job list, detail and rows were readable with `imports.job.run` alone, including uploaded supplier phones and TIN/BIN. | `selectors.jobs(organization, actor)` keeps only the kinds the person may view organization-wide (404 otherwise). Test: `test_the_job_list_and_rows_show_only_the_kinds_the_person_may_view` |
| S3 | Template permission: the code needed write permissions, the docs said view. | Templates need the view permission (code matches D-048 (3) and API.md). Test: `test_a_template_needs_only_the_view_permission_of_its_kind` |
| S4 | A long dry run holds the SKU counter row, so creating an item with the same prefix waits. | **Accepted and recorded** in D-048 (12) with `FUTURE(14.4)` (in-memory counters for a dry run) |

## Nice to have (accepted, recorded in D-048 (12))
N1 JSON float into a custom NUMBER value via `str()`; N2 export audit entry written in the view; N3 blank rows of a 10 MB sheet are not counted against `MAX_ROWS`; N4 raw error text in `job.failure`.

## Verified OK by the reviewer
Organization isolation (every selector starts at `for_org`; foreign references are "not found"; import jobs of another organization 404); every action declares a permission, writes need organization-wide scope, codes are registered, both matrices list the import URLs; one write path (import adapters call only masterdata services, the dry run is the real calls rolled back); idempotency on upload, commit and discard; no float for money or quantity; no migration edited, `RunSQL` has reverse SQL; no colours, all HTTP through `src/api/`, error states and `t()` everywhere; `FUTURE` markers present, nothing built ahead; downloads send `nosniff` and `attachment`.
