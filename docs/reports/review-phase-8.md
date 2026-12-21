# Review: phase 8 (2026-12-20)

## Run 1, at 1eac57d: FAIL
| Id | Finding | Outcome |
|---|---|---|
| B1 | Saving any report with a period answered 500 (dates into JSON); no test covered it | FIXED, `test_a_report_with_a_period_is_saved_with_only_the_dates_chosen` |
| S1 | A saved report would freeze the default period of the day it was saved | FIXED, same test; D-075 (9) |
| S2 | The production realm also accepted the localhost redirect addresses | FIXED, `DEV_ORIGIN_A..C`; D-079 (6) |
| S3 | Audit trail and user activity loaded the whole period for every page | FIXED, `test_the_audit_reports_read_only_the_page_asked_for` |
| S4 | `.env.example` lacks `APP_HOSTNAME`, `APP_PUBLIC_URL`, `APP_PORT` | NEEDS A PERSON (the agent may not read or edit the file); in STATUS.md |
| N6 | Wrong table name in DATABASE.md | FIXED |
| N1, N2 | Snapshot list and dashboard list logic sits in views | OPEN, TODO.md |
| N3 | Statement files are built also for e-mails that are then skipped | OPEN, TODO.md |
| N4 | Statement files are stored without the organization prefix | OPEN, TODO.md |
| N5 | A report left RUNNING by a crashed worker is never closed | OPEN, TODO.md (14.3) |
| N7, N8 | `report_selectors.py` is long; repeated scope lookups in the item list | OPEN, TODO.md (14.1) |

Verified by the reviewer: inventory invariants, snapshot immutability, authorization of every new URL, export safety,
new migrations only, tests not weakened, nothing built early.

## Run 2, at 820feb0: PASS
B1, S1, S2 and S3 confirmed fixed; no new blocker or "should fix". New notes: N9 the FUTURE(14.3) marker was missing
(added); N10 no automated check that the production overlay sets `DEV_ORIGIN_A..C`; N11 the audit log has no
`(organization, at)` index (14.1); N12 the saved-report test does not run the saved report afterwards.
