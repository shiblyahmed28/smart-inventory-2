# Module: Warehouses and locations

Backend app: `backend/apps/warehouses/` · Frontend: `frontend/src/features/warehouses/` · Built in: 4.1–4.3 · Status: backend of warehouses, locations and levels **built in 4.1** (D-050); warehouse scope, team, item policies, import and demo data **built in 4.2** (D-051); screens 4.3. See TODO.md

## Purpose
Warehouses (stores, depots, sites) with a configurable location tree, capacity and status; the warehouse team derived from role assignments; item-warehouse policies (allowed, min/max, reorder point, lead time, default location).

## Users and permissions
| Role / permission | Can |
|---|---|
| `warehouses.warehouse.view` (4.1) | read warehouses, their location tree, locations and level names |
| `warehouses.warehouse.create` / `.edit` (4.1) | create a warehouse / change, deactivate and reactivate it, move it to another unit |
| `warehouses.location.manage` (4.1) | create, change, move, deactivate locations, make them in bulk, rename the levels |
| `warehouses.policy.manage` (4.2) | create, change and remove item-warehouse policies and item type rules (in the warehouses the caller reaches) |

Scope (4.2): a caller reaches the warehouses their scope lists: named in a role or assignment list (scope WAREHOUSES), or under an organization unit (scope ORG_UNIT, subtree included, a warehouse added or moved later follows at once), or all (organization-wide). Locations, item policies and type rules follow their warehouse. A warehouse with no unit is reached by organization-wide roles and by lists that name it. Creating or editing a warehouse needs the permission for the unit it is put in; the levels of the whole organization need an organization-wide role.

## Entities
Warehouse (type CENTRAL/REGIONAL/DEPOT/WARD/SITE/VIRTUAL_TRANSIT/QUARANTINE, status, org unit, address, geo), LocationLevel (org-defined names and depth), Location (tree, full code e.g. A-03-R2-S4, capacity qty/weight/volume, pickable/receivable, status ACTIVE/INACTIVE/MAINTENANCE/BLOCKED), ItemWarehousePolicy, ItemTypeWarehouseRule. System locations per warehouse: RECEIVING, DISPATCH, IN_TRANSIT (virtual), QUARANTINE.
(Full columns: `docs/DATABASE.md`.)

## Workflow
No document state machine in this module.

## Business rules
1. INACTIVE/BLOCKED locations accept no posting; MAINTENANCE blocks receipts only (setting `warehouses.maintenance_receipts`, off by default; issues out of a location under maintenance are always allowed). The worst status of the location, its ancestors and its warehouse counts: a blocked rack blocks every shelf under it. `selectors.can_post_to(location, "IN"|"OUT")` answers, `ensure_can_post_to` raises 422 `location_not_postable` (the posting service calls it for every line, after share-locking the warehouse, the location and its ancestors). `is_pickable` and `is_receivable` are hints for picking and putaway, not posting rules.
2. Capacity is soft (warn) by default, hard per warehouse setting `inventory.capacity_check`. Quantity capacity is in the location's unit of measure, weight in kg, volume in m³; a dimension with no capacity is not checked. `selectors.capacity_check` / `ensure_capacity` compare `current + adding` (the caller supplies both, in the capacity unit); exactly full fits.
3. **The team** is read from the role assignments (`selectors.team`, `GET /warehouses/{id}/team/`): whoever holds a role in force today whose scope reaches the warehouse, grouped by role; whole-organization holders only with `?include_organization_wide=1`. Warehouses have no in-charge fields.
4. A warehouse added to an org unit (or moved to it) is automatically in the scope of ORG_UNIT assignments on that unit; one moved away leaves it.
5. **Location codes.** A location has one `code` (a segment: capital letters, digits, `.` `_`, up to 20, no `-`) and a `full_code` that joins the segments from the top (`A-03-R2-S4`). The full code is unique in the warehouse; a segment may repeat under different parents. The code never changes (it is on labels); the location can be moved.
6. **Levels.** Depth 1 is the top. The organization has a default set (Zone, Aisle, Rack, Shelf, Bin), renameable in English and Bangla and extendable to 10; one warehouse may have its own set instead. A location cannot be deeper than the levels; a level in use cannot be dropped.
7. **System locations.** Every warehouse has RECEIVING, DISPATCH, IN_TRANSIT (virtual) and QUARANTINE, made with it. They cannot be moved, deactivated or hold sub-locations; their names and capacity can be edited.
8. **Moving** a location takes its whole subtree along; it is refused under itself or a descendant (cycle), into another warehouse, under an inactive or system location, beyond the deepest level, or onto an existing full code. Structure changes in one warehouse run one at a time (a row lock). **Locking (phase 4 review, D-054):** create, move, bulk creation and warehouse-level level changes all take the warehouse row first; anything that checks a depth against the level names then takes a shared advisory lock on the organization's levels, and saving the organization's own level set takes it exclusively, so a level cannot be dropped while a place is made at that depth and two saves of the set cannot both create a depth (a leftover conflict is 409 `levels_changed`). The path column holds ten levels (`varchar(400)`). A location import is one transaction, so its first step locks every warehouse the file names, in id order (`services.lock_warehouses`), and two imports can never wait for each other; the cost is that other writers in those warehouses wait while an import runs. Creating a place or deactivating or reactivating a location locks the parent row, so an active place is never left under a deactivated parent.
9. **Deactivation.** A warehouse or location that still holds stock (a balance with on hand other than zero, or something reserved; built in 5.1, `stock_presence.py`, D-055) cannot be deactivated: 409 `has_stock`. A location with active sub-locations cannot be deactivated; a location cannot be reactivated under an inactive parent or in an inactive warehouse; nothing is added to an inactive warehouse. Rows are never deleted.
10. **Bulk creation.** `levels` has one entry per depth; each code is made under every location of the entry above (Rack R1–R10 then Shelf S1–S5 under a zone is 10 racks and 50 shelves). All or nothing, at most 2000 rows, one audit entry for the call; `preview` returns the codes only; `skip_existing` leaves existing codes alone and builds below them.

11. **Item-warehouse policies.** One `ItemWarehousePolicy` per (item, warehouse): `is_allowed`, minimum, maximum, reorder point and quantity (item's base unit), lead time (days), default location (an active, non-virtual place of the same warehouse), ABC class. `ItemTypeWarehouseRule`: whether a warehouse may hold a whole item type. `selectors.is_item_allowed(item, warehouse)`: the item's policy wins, then its type's rule, else allowed (`item_decision` says which one decided); `ensure_item_allowed` is 422 `item_not_allowed` (the posting service calls it for stock arriving at a place). A missing row is "no policy", not "not allowed". Rows are removed to go back to the default; the audit entry keeps them. `FUTURE(6.7)`: reorder alerts read the levels; `FUTURE(12.1)`: putaway reads the default location.
12. **Import and export** (`apps/imports`): kinds `WAREHOUSE` and `LOCATION` call the same services as the screens. A location row is `warehouse` + `full_code`; the parent is the full code without its last segment and must exist or be in an earlier row (rows run from the top of the tree down); system locations are not imported or exported.
13. **Demo data** (`seed_demo`, order 38): WH-A Central Store and WH-C Sylhet Site under Head Office, WH-B Chattogram Depot under the Chattogram Region, trees such as `A-01-R2-S3`, six item policies in WH-A.

## Screens (built in 4.3, `frontend/src/features/warehouses/`)
| Screen | Route | Needs | Mockup | API used |
|---|---|---|---|---|
| Warehouse list: search, status and type filters, location count, New warehouse | `/warehouses` | `warehouses.warehouse.view` (New: `.create`) | theme.html#warehouse | `/warehouses/` |
| Warehouse page, tabs **Locations** · **Team** · **Item policies** · **History**; Edit, Deactivate / Reactivate. A warehouse outside the scope shows "Warehouse not found" (the API's 404) | `/warehouses/:id` (`?tab=team`, `?tab=policies`, `?tab=audit`) | view (Edit: `.edit` in that warehouse) | theme.html#warehouse | `/warehouses/{id}/`, `/locations/`, `/warehouses/{id}/team/`, `/item-warehouse-policies/`, `/item-type-warehouse-rules/`, `/audit-logs/` |
| Location level names (organization set, or a warehouse's own) | `/warehouses/levels` | view (save: `warehouses.location.manage`; the organization's set needs it organization-wide) | - | `/location-levels/` |

- **Locations tab:** the tree (system places first, marked System / Virtual; status chips for maintenance, blocked, inactive; "Show inactive"), the level names as a chip (Zone › Aisle › Rack › Shelf › Bin), a detail panel (name, level, status, pickable / receivable, capacity) with Edit, Move and Deactivate, **drag to move** (onto a place = inside it; between two = beside them) and a **Move** dialog for keyboards and phones; both go through `POST /locations/{id}/move/`, so a cycle, a tree that gets too deep and a clash of codes are refused by the server and shown in a message. System places cannot be dragged or edited. **Add location / Add inside selected** (code, names, pickable, receivable, capacity quantity + unit, weight, volume) and **Add many** (bulk dialog: one entry per level, a numbered range such as R1-R10 with zero padding or a list of codes, "skip codes that already exist"; **Check** writes nothing and lists what would be made, **Create** writes all or nothing). The capacity meter of the mockup (use of capacity) waits for stock: `FUTURE(6.4)`; capacity limits are shown now.
- **Team tab:** read-only, straight from `/warehouses/{id}/team/`, with a switch for organization-wide roles and a link to Users. Nothing is edited here (no in-charge fields).
- **Item policies tab:** the table of `/item-warehouse-policies/` with search and paging, inline edit of one row (allowed, minimum, maximum, reorder point and quantity, lead time, default location, ABC class), Remove, **Add policy**; under it the **item type rules** (block a type here, switch allowed, remove). Editing needs `warehouses.policy.manage` in that warehouse; without it the tab is read-only.
- **Shared components:** `components/WarehousePicker` (a dropdown over the warehouses the caller reaches, single or multiple, usable as a form field) and `components/LocationTreeSelect` (a tree dropdown over one warehouse's locations, system places left out, an `exclude` list for the subtree being moved).
- **Role assignments:** the assign dialog now offers the scope **Warehouses** with a required multi-select (`AssignModal`), and `ScopeChip` shows one chip per warehouse code (Users page, role page). Role default lists (`default_warehouses`) have no editor (owner decides, TODO.md); the role page lists them read-only (4.4).
- **Setup checklist:** the "Warehouses" and "Locations" steps now count rows (a person without `warehouses.warehouse.view` sees "No access" and the step is left out of the progress).
- **Menu:** Master data › Warehouses, shown only with `warehouses.warehouse.view`.
- **Checked in 4.3:** vitest (`warehouses.test.tsx`: list, create, 404 page, team, inline policy edit, bulk check then create of 50, assignment with warehouses, chips, Bangla), Playwright `warehouses-phase4.spec.ts` (create a warehouse + 50 locations through the bulk dialog; a store keeper sees only WH-A and gets "not found" for WH-B; the Team tab of WH-A), and a manual walk in the browser (English and Bangla, Classic, Dark and Green themes, 360 px).

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| — | | | |

## As built (4.1)
Backend only. `backend/apps/warehouses/`: `models.py` (`Warehouse`, `LocationLevel`, `Location`), `services.py` (create/update/status of warehouses and locations, `move_location`, `bulk_create_locations`, `set_levels`, `ensure_system_locations`, `ensure_default_levels`), `selectors.py` (lists, `location_tree`, `level_rows`, `can_post_to`, `ensure_can_post_to`, `capacity_check`, `ensure_capacity`), `api/`. Setting definitions: `inventory.capacity_check` (SOFT / HARD) and `warehouses.maintenance_receipts` (both settable at organization and warehouse level). Audit actions: `warehouses.warehouse.created / updated / status_changed / deactivated / reactivated`, `warehouses.location.created / updated / moved / status_changed / deactivated / reactivated / bulk_created`, `warehouses.levels.changed`. No events are published yet. No demo warehouses until 4.2 (the seeder builds WH-A, WH-B, WH-C with location trees there).

## As built (4.2)
`selectors.warehouses_in_scope` and the views filter by `scope.warehouse_ids`; `directory.py` is the lookup the authorization engine uses; `selectors.team`, `item_policies`, `type_rules`, `item_decision`, `is_item_allowed`, `ensure_item_allowed`; `services.create/update/delete_item_policy`, `create/update/delete_type_rule` (audit actions `warehouses.policy.created / updated / deleted`, `warehouses.type_rule.created / updated / deleted`); endpoints `/warehouses/{id}/team/`, `/item-warehouse-policies/`, `/item-type-warehouse-rules/`; `seed.py`; `apps/imports/entities/warehouses.py`; permission `warehouses.policy.manage` (Store In-Charge). Tests: `test_scope.py`, `test_team.py`, `test_policies.py`, `test_seed.py`, `apps/imports/tests/test_warehouse_import.py`, `tests/authz/test_warehouse_scope.py`.

## As built (4.4)
- **Custom fields on warehouses:** the entity `WAREHOUSE` of the Custom fields screen now works. `create_warehouse` and `update_warehouse` take `custom_fields` `{code: value}` and store it in the same transaction through `masterdata.services.apply_custom_values` (the checks of items and suppliers: type, choice list, required, unique, all problems together as `custom_fields.<code>`); the audit entry carries the values; every warehouse answer has `custom_fields`; the form asks for the fields, the warehouse page shows them, and the warehouse import and export have `cf.<code>` columns. A required warehouse field makes an import row without it an error.
- **Location tree:** a parent with children is open unless the person folds it, so a place added inside a closed parent is in view.
- **Role page:** a WAREHOUSES default scope also lists its warehouse codes (read-only; the default list is set through the API).
- **Manual cases:** `docs/MANUALS.md` TC-WH-01..16, run live in `frontend/e2e/phase4-cases.spec.ts`.

## Open points
- Location barcodes are identifiers of the inventory app (`LOC-…`, 7.1); occupancy next to capacity is not shown yet (TBD).
