# Review of phase 4: warehouses and locations

Date: 2026-12-18 · Reviewer: `phase-reviewer` (read-only) · Scope: commits f2a10f2, 31fd610, 8802abd, ca67c77 and the audit fixes dbcec52, 4285164, 482155e, 82e2e52.
Tests run by the reviewer on a private database (`test_review4`): `apps/warehouses tests/isolation tests/authz core/rbac apps/imports`, 858 passed. Two throwaway probe tests were run and deleted.

**First verdict: FAIL** (one blocker). The lead checked B1 against the code (see below). **Final verdict: PASS WITH FIXES, all fixed** (see "Re-review" at the end; fixes in commits a347bbb, 9a9c06c, 55411d0, 38f3326 and c18fd82).

## Blocker (must fix before `/phase-done 4`)
**B1. `backend/apps/warehouses/models.py:117`: a location at depth 9 or 10 gives a 500 error.**
- `path = models.CharField(max_length=300)` holds `/<uuid>/…/`, which is 1 + 37 × depth characters: 297 at depth 8, 334 at depth 9, 371 at depth 10.
- The product allows ten levels: `MAX_LEVELS = 10` (`services.py:50`), `LevelsInputSerializer max_length=10`, the database check `depth ≤ 10`, `LevelsPage.tsx` `MAX = 10`, `BulkLocationsDialog.tsx`, and `docs/modules/warehouses.md:31` ("extendable to 10").
- Probe: with ten organization levels, a chain D1…D10 failed at depth 9 with `django.db.utils.DataError: value too long for type character varying(300)`; nothing catches `DataError`, so the user sees a 500. `move_location` (`services.py:679-690`) and `bulk_create_locations` (`services.py:815`) write the same column.
- No test goes past depth 3 to 6.
- Fix: a **new** migration that widens `path` (at least 400 characters, or a `TextField`); never edit `0001`. Tests: a depth-10 chain, bulk creation down to depth 10, a move that makes a subtree reach depth 10. Say the path length in `docs/DATABASE.md`.

## Should fix before closing
- **S1. `core/rbac/selectors.py:263-286` (`assignments_reaching_warehouse`, behind `GET /warehouses/{id}/team/`):** one or two queries per assignment whose scope comes from an organization unit (`unit_with_descendants` reloads every unit; `directory.in_units`), and every active assignment of the organization is loaded and filtered in Python; the response is not paginated. About 2,000 queries for 1,000 unit-scoped users. Fix: build the unit tree once, fetch the warehouses of all units in one call (or filter in SQL); add a query-count test.
- **S2. `services.py:254-310` (`set_levels` for the organization's own set):** not locked; two saves at once can both create the same depth and the loser raises an uncaught `IntegrityError` (500, the unique constraint has `nulls_distinct=False`). `create_location` checks depth (`services.py:557`) with no lock shared with `set_levels`, so a level can be dropped while a location is made at that depth. Fix: lock the organization row (or an advisory lock) in both places, turn a leftover `IntegrityError` into a 409, add a concurrency test.
- **S3. `services.py:548-572` (`create_location`) is safe against `move_location` only by accident:** `_parent(..., lock=True)` uses `select_for_update().first()` on a model whose default ordering joins the warehouse, so the warehouse row is locked too. The module docstring says structure changes lock the warehouse first, but `create_location` never asks. Changing the ordering, or adding `of=("self",)`, would let a move miss a child created at the same moment and corrupt the tree. Fix: call `_lock_warehouse(warehouse.pk)` first in `create_location`; add a create-versus-move case to `tests/test_concurrency.py` (today it covers move/move, create/create, bulk/create).

## Nice to have
- N1 `api/views.py:323-334` `LocationLevelView._levels`: without `?warehouse=`, `in_use` counts every location of the organization, including warehouses with their own level set and warehouses outside the caller's scope; this disagrees with `set_levels` (`services.py:290-291`) and leaks a little about out-of-scope depth.
- N2 `services.py:341-348`: a unit-scoped user who creates a warehouse without a unit gets 400 "Organization unit not found" on `org_unit`; the message should say an organization-wide role is needed.
- N3 `services.py:407-410`: a status change through `PATCH /warehouses/{id}/` is audited only as `…updated`, not `…deactivated` / `…reactivated` as `set_warehouse_status` does; an audit search by action misses it.
- N4 `services.py:814-816`: bulk create makes a second `bulk_update` of `path` over up to 2,000 rows (could be set before the insert if the UUIDv7 key is generated in Python; not checked).
- N5 `models.py:158`: the `(warehouse, path)` B-tree cannot serve `path LIKE 'x%'` without `varchar_pattern_ops`; fine at today's sizes, note for big trees.
- N6 `frontend/src/api/warehouses.ts:376`: `useTypeRules` asks for `page_size: 200` and never pages; rules past 200 are dropped.
- N7 `core/rbac/api/serializers.py:104-115`: `assignment_payload` runs one `codes_of` query per assignment with a warehouse list (N+1 on `/role-assignments/`).
- N8 `core/rbac/models.py:125-145`: `core.rbac` depends on `apps.warehouses` at schema level (foreign keys; `rbac.0003` depends on `warehouses.0001`); the Python layering is intact and D-051 (3) records it.

## Verified OK (by the reviewer)
- One posting path: nothing in phase 4 writes movements or balances; the posting checks are read-only selectors; no `float`.
- Organization isolation: every selector starts from `for_org`; ids in bodies are checked against the organization and the warehouse; warehouse lists of roles and assignments are validated through the directory; isolation suite passes.
- Warehouse scope: `warehouse_field` filters list, detail, locations, policies and rules; a warehouse named in a body is resolved under the action's own permission and checked again by the services; import and export of WAREHOUSE and LOCATION need the permissions organization-wide; the rbac version is bumped when a warehouse is created or moves unit; no Celery jobs or notifications in warehouses.
- Layering: `core/` never imports `apps.*`; cross-app writes go through services; views are thin (about 350 lines).
- Concurrency: move/move cannot make a loop; duplicate codes are 409s; bulk create is all or nothing and capped at 2,000 rows before anything is written; `width` limited to 0-10.
- Migrations: committed once and never edited; no `RunSQL`. Data integrity: checks and unique constraints present. Secrets: none. Tests: no skip or xfail added. Frontend: no hard-coded colours or fonts; loading, empty and error states; all strings through i18n. Docs match the code except the path length (B1).

## Resolution (2026-12-18, "fix all")
| Finding | What was done | Evidence |
|---|---|---|
| B1 path too short | `path` varchar(400), migration `warehouses.0003`; index with `varchar_pattern_ops` (also N5) | `test_deep_tree.py` (4 cases) failed first with `DataError: value too long for type character varying(300)`, pass now |
| S1 team queries | `units_reaching_unit` + `assignments_reaching_warehouse(..., org_unit_id=…)` read the unit tree once | `test_team.py`: 9 queries for 3 assignments and 63 for 30 became equal; agreement with `assignment_scope` across nested, sibling, closed and inherited units |
| S2 levels race | advisory lock on the organization's levels (exclusive when saving the set, shared when checking a depth); `IntegrityError` becomes 409 `levels_changed` | `test_concurrency.py`: two failed first (`IntegrityError` on `uniq_location_level_depth`; a place at a depth with no level), pass now |
| S3 create versus move | `create_location` locks the warehouse first | the same file: the test failed first with `OperationalError: deadlock detected`, passes now |
| N1 `in_use` | counts only warehouses without their own set and only those in the caller's scope | two tests in `test_api.py::TestLevels`, failed first |
| N2 unit message | 400 `required` on `org_unit`, "Choose an organization unit…" | `test_api.py` (the existing 400 assertion kept, message added) |
| N3 audit by PATCH | the status action is also recorded (`updated` kept: an existing test asserts it) | two tests in `test_api.py`, failed first |
| N4 second `bulk_update` | **not changed**: the primary key comes from the database (`UUIDv7()` default) and Python 3.13 has no UUIDv7, so the path cannot be set before the insert; one statement | D-054 |
| N5 pattern index | done with B1 | migration `0003` |
| N6 type rules paging | `useTypeRules` follows every page (stops at 50) | vitest "reads every page, not only the first 200 rules", failed first (200 of 230) |
| N7 assignment list | `assignment_payloads` reads the codes of a page with one query | `test_team.py`: 7 queries for 2 and 17 for 12 without the fix, equal with it |
| N8 schema dependency of rbac on warehouses | **not changed**: a conscious choice, D-051 (3), restated in D-054 | |

## Re-review (2026-12-18): PASS WITH FIXES, all fixed
The second phase-reviewer run found no blocker, confirmed B1, S1-S3 and N1-N7 fixed (468 tests green on a private database) and raised:
| Finding | What was done | Evidence |
|---|---|---|
| S1 imports hold warehouse locks for a whole transaction; two imports in opposite warehouse order deadlock | `Entity.prepare` hook; the location import locks the warehouses of the file in id order first (`services.lock_warehouses`); accepted and written in D-054 (7) | `test_concurrency.py` (the control deadlocks, the helper does not); `test_warehouse_import.py` (locks taken in id order before the first row) |
| S2 the "in use" rule was in the view and in `set_levels` | `selectors.levels_depth_in_use(organization, warehouse, reachable=…)`, used by both | `test_levels_review.py` |
| N1 first-levels race | `ensure_default_levels` makes the levels under the exclusive levels lock | `test_levels_review.py` |
| N2 `levels_changed` undocumented and untested | API.md; a test for the `IntegrityError` branch | `test_levels_review.py` |
| N3 rbac.md wording | says what is measured; says `user_ids_with_role_in_scope` still builds scopes | docs |
| N4 agreement test covered two kinds of scope | the test now also has named list, role list, none and everyone | `test_team.py` |
| N5 migration reverse / unneeded dependencies | reverse limit written in D-054; the migration is not edited | D-054 (7) |
| N6 move / bulk read the parent unlocked | `_parent(..., lock=True)` in move and bulk, and the parent is locked when a child is reactivated | `test_concurrency.py` failed first with "an active place is left under a deactivated parent" |
Final runs after these fixes are in `STATUS.md`.
