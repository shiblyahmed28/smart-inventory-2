# Audit: phase 8 (dashboards, reports, v1.0 release)

Started 2026-12-20 at commit 95c19b6. Before it, on that code: `make check` passed (2681 + 2 timing backend, 276 frontend).

**Verdict: CLEAN** (2026-12-20, after the fixes listed at the end).

Checks after the fixes: `make check` OK (2697 + 2 timing backend, 279 frontend) · full Playwright 94 passed, 9 skipped
(the demo walk needs the demo history) · `make migrate-check` OK · `ledger_verify` agrees. The issues-register filters
were looked at in Bangla at 360 px (Playwright screenshot); they were not used by hand in a browser.

## 8.5 Standard report pack — GAPS
DONE: T1a, T1b, T1d, T2c, R2, AC3, D1–D3, commit. DEVIATION-RECORDED: AC2 (audit reports, D-077).
| Item | Status | Missing | Fix |
|---|---|---|---|
| T1c | PARTIAL | issues register cannot filter by receiver type, department, purpose; no D-entry (`reports/flows.py:123`) | FIXED |
| T2b | PARTIAL | index use checked only for the item ledger (`test_report_volume.py:53`) | FIXED |
| T2a, AC1 | PARTIAL | user activity and audit trail tested with `>=` counts only | FIXED |
| DNT | PARTIAL | no `FUTURE` note for requisition/procurement reports | FIXED |
| R1 | note | no pack-level other-organization test; view-only default of keeper/auditor untested | FIXED |

## 8.2 Dashboard screens — GAPS
DONE: all other items (tasks, acceptance criteria, docs, commit). DEVIATION-RECORDED: the two chart/grid libraries (D-074).
| Item | Status | Missing | Fix |
|---|---|---|---|
| Rule: FUTURE note | MISSING | no `FUTURE` note for the custom widget builder | FIXED |
| note | — | echarts and react-grid-layout not listed in `docs/DEPENDENCIES.md` | FIXED |

## 8.1 Dashboard engine — GAPS
DONE: tasks, acceptance criteria, docs, commit.
| Item | Status | Missing | Fix |
|---|---|---|---|
| R2 FUTURE note | PARTIAL | no `FUTURE(15.2)` note for AI widgets at the widget registry | FIXED |

## 8.3 Report engine — GAPS
DONE: tasks, acceptance criteria, other docs, commit. DEVIATION-RECORDED: definitions live in code (D-075).
| Item | Status | Missing | Fix |
|---|---|---|---|
| R2 FUTURE notes | PARTIAL | no note for report subscriptions (13.4) | FIXED |
| D1 | PARTIAL | `docs/API.md:29` still describes `POST /reports/{code}/run/` | FIXED |
| D2 | PARTIAL | `docs/DATABASE.md:175` still lists tables never built | FIXED |

## 8.4 Report screens — GAPS
DONE: all other items. DEVIATION-RECORDED: export buttons on the other list pages came in 8.5 (D-076).
| Item | Status | Missing | Fix |
|---|---|---|---|
| 11 | MISSING | no `FUTURE(13.4)` note at saved reports (same as 8.3) | FIXED |
| 14 | PARTIAL | the e2e run checks columns only in the CSV, not in XLSX and PDF | DONE: proved by `test_reports.py` in all three formats |
| 16 | PARTIAL | auditor did not run e2e | DONE: full e2e at 45bd2bc, 93 passed |

## 8.6 Snapshots, e-mail, search — CLEAN
Notes: a leftover "Analytics (later)" row in `docs/API.md`; in search, five matching transfers hide all other documents.

## 8.7 Demo and production stack — GAPS
DONE: seed, scripts, pending-VM note, demo spec, restore, headers, docs.
| Item | Status | Missing | Fix |
|---|---|---|---|
| T2 | PARTIAL | images pinned by tag, not digest (TBD in TODO) | DEFERRED (14.2) |
| T4 | PARTIAL | demo steps 2–3 show less than the story (custom field; creating the role) with no note | FIXED |
| A6 | PARTIAL | demo spec skips in a plain `make e2e` | FIXED |
| A7 | PARTIAL | no frontend test for the new "not found" on document and transfer pages | FIXED |
| D5 | PARTIAL | new variables not in `.env.example` (rules block reading or editing it) | NEEDS A PERSON |
| R2 | PARTIAL | no `FUTURE(14.x)` notes in the production files | FIXED |
| other | — | seeded history: `created_at` and audit times are the seed day (database default); `make check` does not validate the prod overlay; STATUS.md numbering | FIXED |

## 8.8 Manual tests and docs — GAPS
DONE: sections added, demo script run and logged, docs, commit. Every test named in the new rows exists.
| Item | Status | Missing | Fix |
|---|---|---|---|
| DASH-05, DASH-06, SNP-04, SRCH-02, RPT-12, RPT-14 | PARTIAL | the cited tests prove only part of the row | FIXED |
| DASH-02, RPT-15 | PARTIAL | wrong or incomplete citation | FIXED |
| TC-SCOPE-04 | PARTIAL | row says "item SKU", which DEMO-2 also has; the spec searches a receipt number and location | FIXED |
| AC1 | PARTIAL | no cases for the production stack, backup, restore and smoke test | FIXED |


## Resolution of the open items
- FUTURE notes: `widgets.py` (15.2, custom builder), `reports/registry.py` (9.3, 10.3), `SavedReport` (13.4), `docker-compose.prod.yml` (14.1–14.3).
- Docs: API.md (export path, stale row, new filters), DATABASE.md (report tables), DEPENDENCIES.md (echarts, react-grid-layout), D-079 (clock of `created_at`, demo spec skipped without `DEMO_STORY`), MANUALS.md (citations, TC-SCOPE-04 wording, TC-REL-01..03, TC-RPT-17, demo script note), STATUS.md numbering.
- Code: issues-register filters; search "documents" sorted across transfers and transactions.
- Tests: `test_report_pack.py`, `test_search.py`, `test_snapshots.py`, `test_widgets.py`, `test_layouts.py`, `tests/isolation/test_analytics_isolation.py`, vitest for the filters and the two "not found" states.
- 8.4 #14: column choice in XLSX and PDF is proved by `test_reports.py` (all three formats); the e2e spec was left as it is.

## Left, needing a person (not code gaps)
- `.env.example`: `APP_HOSTNAME`, `APP_PUBLIC_URL`, `APP_PORT` (the file cannot be read or edited by the agent).
- Images pinned by tag, not digest (TBD in TODO.md, 14.2); `make check` does not validate the production overlay (14.3).
