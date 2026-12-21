# Module: RBAC (roles, permissions, warehouse scope)

Backend app: `backend/core/rbac/` · Frontend: `frontend/src/features/rbac/` · Built in: 1.3–1.4, 4.2 (warehouse scope) · Status: see TODO.md

## Purpose
The one authorization engine of the system. Permissions are registered in code; administrators build roles from them; roles are assigned to users with a warehouse scope. `effective_scope(user, org, permission)` answers every access question for the API, reports, dashboards, exports, search, notifications, jobs and AI tools.

## Users and permissions
| Role / permission | Can |
|---|---|
| `rbac.role.view/create/edit` | manage roles |
| `rbac.assignment.manage` | assign roles inside own scope |
| Super Admin | everything, every organization |

## Entities
Permission (code `module.resource.action`, bn/en name, sensitive flag, concept alias e.g. STOCK_IN), Role (org, names, default scope), RolePermission, RoleWarehouseScope (role default warehouses), RoleAssignment (user, role, scope_mode INHERIT/ORGANIZATION/ORG_UNIT/WAREHOUSES, validity dates), RoleAssignmentWarehouse.
(Full columns: `docs/DATABASE.md`.)

## Workflow
No document state machine in this module.

## Business rules
1. Backend enforces everything; React only hides. Out-of-scope objects return 404, missing permission 403.
2. Effective access = union of all active assignments whose role has the permission.
3. Nobody grants a permission or a warehouse they do not hold themselves; nobody edits their own assignments.
4. Changes take effect on the very next request (cache version bump).
5. No hard-coded `incharge_user` fields anywhere: warehouse teams are derived from assignments.
6. `DASHBOARD_VIEW` and `MANAGEMENT_DASHBOARD_VIEW` stay separate permissions.
7. Every view declares its permission; a startup check fails otherwise. An authorization-matrix test covers every URL.

## Screens
| Screen | Route | Mockup | API used |
|---|---|---|---|
| Roles list (left) and role editor (right): names, permissions grouped by module with SENSITIVE marks and a filter, assignments card, new role, deactivate / reactivate | /admin/roles | theme.html#roles | `/roles/`, `/roles/{id}/permissions/`, `/permissions/`, `/role-assignments/` |
| User → Roles tab (assignments with scope chips; assign and revoke) | /admin/users/:id | theme.html#roles (assignments card) | `/role-assignments/`, `/users/{id}/effective-access/` |

**As built (1.5).** `frontend/src/features/rbac/`. The editor is read-only without `rbac.role.edit`; saving sends the names (`PATCH`) and the permission list (`PUT`). A refused save (for example `cannot_grant`) shows the server's message in the language the user reads now. The assign dialog offers the scopes Whole organization and Organization unit (and below); warehouse chips arrive with 4.3 (`FUTURE(4.3)`).

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| — | | | |

## Permission catalogue (starter — each app registers its own codes in `permissions.py`; keep this table current)
| Module | Permissions (concept alias in brackets) |
|---|---|
| platform | `users.user.view/create/edit/deactivate` [USER_*], `users.user.reset_password`, `users.employee.view/manage`, `users.session.force_logout`, `rbac.role.view/create/edit` [ROLE_*], `rbac.assignment.manage`, `orgs.organization.manage`, `orgs.unit.manage`, `audit.log.view`, `audit.login.view`, `settings.config.view` [SETTINGS_VIEW], `settings.config.manage` [SETTINGS_MANAGE], `settings.email.manage`, `notifications.rule.manage`, `files.attachment.view`, `files.attachment.upload` |
| masterdata | `masterdata.item.view` [ITEM_VIEW] (**3.1**; also reads units, categories, types, brands, manufacturers), `masterdata.item.create/edit` [ITEM_*] (**3.2**; items need them organization-wide), `masterdata.category.manage` (**3.1**; categories, item types, brands, manufacturers), `masterdata.uom.manage` (**3.1**; units and conversions), `masterdata.supplier.view/manage` (**3.3**), `masterdata.party.manage` (**3.3**; parties are read with `masterdata.item.view`), `masterdata.customfield.manage` (**3.2**), `imports.job.run` (**3.5**; opens Excel import and export, the kind's own masterdata permission is also needed, organization-wide) |
| warehouses | `warehouses.warehouse.view` [WAREHOUSE_VIEW] (**4.1**; also reads locations, level names, the team, policies and rules), `warehouses.warehouse.create` / `.edit` [WAREHOUSE_*] (**4.1**), `warehouses.location.manage` (**4.1**; locations, bulk creation, levels), `warehouses.policy.manage` (**4.2**; item-warehouse policies and item type rules; held by Store In-Charge) |
| inventory | `inventory.stock.view` [STOCK_VIEW] (**5.4**), `inventory.stock.view_value` (**5.3**), `inventory.opening.post` (**6.1**), `inventory.stock_in.post` [STOCK_IN] (**5.4**: lots, attach / detach; **6.2**: stock-in documents), `inventory.stock_out.post` [STOCK_OUT], `inventory.return.post` (**6.3**), `inventory.adjustment.post` (**6.3**) [STOCK_ADJUST], `inventory.status.change` (**6.3**), `inventory.pool.move`, `inventory.pool.manage` (**CR-101**), `inventory.transaction.reverse` (**5.5**), `inventory.reservation.manage` (**6.5**), `inventory.reorder.acknowledge` (**6.7**), `inventory.transfer.create/approve/dispatch/receive` (**6.5**) [TRANSFER_*] |
| identification | `identification.label.print` (**7.1**), `identification.template.manage` (**7.1**), `identification.identifier.manage` (**5.4**), `identification.policy.manage`, `inventory.mass_stock_in.post`, `inventory.mass_stock_out.post` |
| identification | Set identification policies |
| analytics | `analytics.dashboard.view` [DASHBOARD_VIEW], `analytics.dashboard.management_view` [MANAGEMENT_DASHBOARD_VIEW], `analytics.dashboard.manage` (**8.1**), `analytics.report.view` [REPORT_VIEW], `analytics.report.export` [REPORT_EXPORT], `analytics.report.manage` (**8.3**), `analytics.snapshot.view` (**8.6**; standard roles Org Admin, Management, and since 8.7 Store In-Charge) |
| workflow | `workflow.requisition.create/view/approve` [REQUISITION_*], `workflow.requisition.issue`, `workflow.requisition.view_all` (the requisition codes and `entitlement.manage` registered in 9.3), `workflow.approval.manage` (registered in 9.1; acting on an approval needs the document's own permission, D-080), `workflow.entitlement.manage`, `workflow.custody.manage`, `workflow.custody.clearance` (both registered in 9.6) |
| procurement / outbound | `procurement.pr.create/approve`, `procurement.po.create/approve`, `procurement.grn.post`, `procurement.inspection.perform`, `outbound.dispatch.create/pick/dispatch/deliver` |
| warehouse_ops | `ops.audit.create` [AUDIT_CREATE], `ops.audit.perform` [AUDIT_PERFORM], `ops.audit.approve` [AUDIT_APPROVE], `ops.putaway.manage`, `ops.condemnation.manage/approve`, `ops.disposal.post`, `ops.gatepass.create/approve/verify` |
| integration | `integration.api_client.manage`, `integration.webhook.manage`, `integration.accounting_export.run`, `printing.template.manage`, `profiles.profile.apply` |
| ai / hardware | `ai.assistant.use`, `ai.forecast.view`, `hardware.device.manage`, `hardware.event.view` |

Sensitive (highlighted in the editor, grants notified to admins): opening stock, adjustment, reverse, settings.config.manage, role/assignment management, stock value, accounting export.

## Reference scenario (automated test from 1.4/4.2; manual TC-SCOPE in MANUALS.md)
Warehouses A, B, C. Abul and Moinal: Store Keeper @A. Hossain and Kamrul: Store Keeper @B. Sumi: Supervisor @A+B. Org admin: whole organization.
- Abul cannot see B or C (lists exclude them; detail → 404).
- Sumi's stock report for Pen shows A = 100, B = 200, total 300; C never appears; her dashboard KPIs equal A + B.
- Abul cannot assign himself Supervisor; Sumi cannot grant scope C.
- Removing Moinal's assignment takes effect on his next request.
Automated since 4.2 for the warehouse-visibility parts (`backend/tests/authz/test_warehouse_scope.py`, against the seeded demo: Abul lists only WH-A and WH-B is 404; Sumi sees A and B, never C; Nazrul reaches A and C through Head Office; Abul cannot give himself Supervisor; Sumi cannot grant C; revoking Moinal's assignment is felt on his next request; the team of each warehouse). The stock parts (Sumi's report 100 + 200 = 300, her dashboard) come with 6.7 and 8.5.

## Open points
- none

## As built (1.3, engine only: no API until 1.4)
- **Registry** (`registry.py`): each app registers its codes in `<app>/permissions.py` (`register(module, PermissionDef(code, name_en, name_bn, sensitive, alias))`), discovered at startup. Codes are `module.resource.action`; a malformed or clashing code raises at import. `manage.py sync_permissions` (also run by the `rbac` seeder and lazily when a role names a registered but unsynced code) copies the registry to `rbac_permission`. **Registered now:** `users.user.view/create/edit/deactivate/reset_password`, `users.employee.view/manage`, `users.session.force_logout` (accounts), `rbac.role.view/create/edit`, `rbac.assignment.manage` (rbac), `orgs.organization.manage`, `orgs.unit.manage` (organizations), `audit.log.view`, `audit.login.view` (audit, 2.1), `files.attachment.view`, `files.attachment.upload` (files, 2.1), `settings.config.view`, `settings.config.manage` (settings_registry, 2.2), `notifications.rule.manage`, `settings.email.manage` (notifications, 2.3). Every other code of the catalogue above is registered by the app that introduces it.
- **Models:** `Permission`, `Role` (organization-owned; `is_system`, `is_customized`), `RolePermission`, `RoleAssignment` (INHERIT / ORGANIZATION / ORG_UNIT / WAREHOUSES, inclusive validity dates, revoked not deleted). `RoleWarehouseScope` and `RoleAssignmentWarehouse` (the warehouse lists) were added in 4.2.
- **`selectors.effective_scope(user, organization, permission) -> Scope`**: the union over the user's active assignments (not revoked, role active, today within `valid_from..valid_to`) whose role has the permission. `Scope` = `granted`, `everything`, `org_unit_ids` (the unit and its active descendants), `warehouse_ids` (every warehouse reached, however the scope was given: 4.2). `granted=False` means no permission (403); an object outside the scope is a 404. A WAREHOUSES scope with an empty list holds the permission with nothing in reach. A super admin reaches everything; an inactive user nothing.
- **Cache:** the whole permission→scope map of a (user, organization) is computed with three queries, memoised for the request (`RbacRequestCacheMiddleware`) and cached in Redis under `rbac:<org>:<version>:<user>:<day>`. Every role, assignment or unit-tree change replaces `rbac_version:<org>` (immediately and again after commit), so the next call sees it. The day is part of the key so date-bounded assignments flip at midnight.
- **Role edits (D-038, phase 1 review):** creating, editing or deactivating a role needs every permission of the resulting role in a scope containing the role's whole reach (its default and each active assignment); nobody edits a role they hold (403 `self_assignment`); only a super admin edits a role every holder of which is org-wide above the editor (e.g. `ORG_ADMIN`). Cached scopes ignore a deactivated membership. `/role-assignments/` follows the caller's unit scope (by the person's unit).
- **Guards** (`services.py`): nobody creates, edits or revokes their own assignment (403 `self_assignment`, also for a super admin); a non-super-admin granter must hold every permission of the role in a scope that contains the target scope (403 `cannot_grant`); revoking and editing follow the same guard. Roles are created, edited (code fixed; editing permissions sets `is_customized`) and deactivated, never deleted. The guard compares organization-unit scopes and, since 4.2, warehouse sets (an ORG_UNIT scope contains the warehouses under it, so a person with WAREHOUSES [A] cannot grant [A, B]; D-051 (4)).
- **Audit:** every role and assignment write calls `core.audit` in the same transaction (2.1); `rbac.role.*` and `rbac.assignment.*` domain events are published after commit.
- **Default roles** (`default_roles.py`): the ten standard roles of REQUIREMENTS §4 per organization, as editable `is_system` copies; permission codes not registered yet are added by a later `seed_demo` while the role is not customized.
- **Demo data** (`seed.py`, order 40): roles for SPECTRUM-DEMO and DEMO-2, memberships and the assignments of MANUALS (orgadmin ORGANIZATION; nazrul ORG_UNIT Head Office; abul, moinal, hossain, kamrul, sumi, guard WAREHOUSES; rahima ORG_UNIT Accounts; mgmt ORGANIZATION; demo2admin in DEMO-2). `superadmin` is the `is_super_admin` flag, not a role. The WH-A/WH-B lists are seeded in 4.2.
- **Built after 1.3:** DRF permission classes and endpoints (1.4), screens (1.5). **Built in 4.2:** warehouse lists. **Not built (later):** approval roles (9.1).

## As built (1.4, enforcement)
- **DRF layer** (`core/rbac/api/permissions.py`): a view sets `permission_classes = [RequiresPermission]` and `required_permission` (one code, or a dict by action / HTTP method; `ANY_MEMBER` = membership only). The class resolves the organization (403 `organization_forbidden`), calls `effective_scope()`, answers 403 `permission_denied` when the permission is not held, and leaves the `Scope` on `request.scope`. An action missing from the dict is denied (fail closed). `HasPermission(code)` builds the class for a single code.
- **Scope on querysets** (`ScopedQuerysetMixin`, used by `OrgScopedViewSet`): `scope_field` is the lookup to the object's organization unit (`org_unit_id` for employees, `profile__org_unit_id` for users, `id` for org units); the queryset is limited to the scope's units, so an object outside it is a 404. Writes that put an object into a unit call `ensure_unit_in_scope` (400 on the unit field). A WAREHOUSES scope has no unit; warehouse-owned data uses `warehouse_field` instead (built in 4.2: `id` on a warehouse, `warehouse_id` on locations, policies and rules; D-051 (1)).
- **System check `rbac.E001/E002`** (`core/rbac/checks.py`): `manage.py check` (and so every start via `make up`) fails for an `api/` view with no permission classes or the deny-all default, or with `RequiresPermission` and no `required_permission`. Allow-list: health, schema, docs.
- **Retrofit:** every `FUTURE(1.4)` super-admin check is gone. Codes per endpoint: `docs/API.md` §4. Employee endpoints use the new codes `users.employee.view/manage`. Reading the organization structure (units, cost centres, fiscal years, tree) needs membership only. `/me/` and `/me/preferences/` need authentication only.
- **`/me/`** lists the effective permissions with their scope for the header (or default) organization; the frontend `useCan()` reads them (a super admin can do everything; a scoped permission needs the unit or warehouse id to match).
- **API:** `/permissions/`, `/roles/`, `/roles/{id}/permissions/`, `/role-assignments/`, `/users/{id}/effective-access/` (API.md). Role editing has its own can't-grant guard: a non-super-admin cannot add a permission they do not hold to a role.
- **Tests:** `backend/tests/authz/test_authorization_matrix.py` (every route: explicit permission, 401 anonymous, result for a user with no permission) and `test_role_matrix.py` (every route and method x every seeded demo user against a hand-written table; a new route fails until it is added; `/me/` equals `effective_scope` for each demo user).


## As built (4.2, warehouse scope; D-051)
- **Lists:** `RoleWarehouseScope` (a role's default list, used when `default_scope_type` is WAREHOUSES and an assignment INHERITs) and `RoleAssignmentWarehouse` (an assignment's own list, scope mode WAREHOUSES), both with a real FK to `warehouses.Warehouse` (PROTECT; migration `rbac.0003` depends on `warehouses.0001`). Services: `assign_role` / `update_assignment` take `warehouses`, `create_role` / `update_role` take `default_warehouses`; each id must be a warehouse of the organization (400 `not_found`), a WAREHOUSES assignment needs at least one, and any other mode takes none. The old list is replaced as a whole; the audit entry shows warehouse codes before and after.
- **`effective_scope` returns the warehouses:** `scope_of_assignment(org, mode, unit, role, warehouse_ids)` gives, for ORG_UNIT, the unit subtree **and** the warehouses under it; for WAREHOUSES the list; for INHERIT the role's. `assignment_scope(assignment)` is the same for a saved assignment. The warehouses of a unit are asked from a **directory** (`core/rbac/directory.py`, registered by `apps.warehouses`) because `core` never imports `apps`; creating a warehouse or moving it to another unit bumps the organization's rbac version, so a warehouse added later is in the unit's scope on the next call.
- **Filtering:** `ScopedQuerysetMixin.warehouse_field` (`id` on warehouses, `warehouse_id` on locations, item policies, type rules) limits a queryset to `scope.warehouse_ids`; `Scope.includes_warehouse(id)` answers one id. A body that names a warehouse outside the scope is a 404 (`get_warehouse_or_404`).
- **Can't-grant with warehouses:** `Scope.contains` compares warehouse sets, and an ORG_UNIT scope lists its warehouses, so a unit lead may grant the warehouses of the unit but not of another unit, and a person with WAREHOUSES [A] cannot grant [A, B] (403 `cannot_grant`). Editing a role's list needs the same reach (`_guard_role_reach`).
- **Team and notifications:** `selectors.assignments_reaching_warehouse` (the people in force today whose scope reaches a warehouse; `/warehouses/{id}/team/` groups it by role; it takes the warehouse's `org_unit_id`, reads the unit tree once with `units_reaching_unit`, and the query count does not grow with the number of assignments (a test compares 3 with 30); a test also checks it against `assignment_scope` for every kind of scope; phase 4 review S1, D-054) and `user_ids_with_role_in_scope(warehouse_id=…)` give the same answer; the latter still builds a scope per assignment with `assignment_scope` (a background job, not a screen).
- **Demo:** `DEMO_ASSIGNMENTS` carry warehouse codes; the warehouses seeder runs first (order 38). An assignment seeded before 4.2 without a list gets it on the next `seed_demo`.
- **Tests:** `apps/warehouses/tests/test_scope.py` (lists, units, later warehouses, roles, guard, API), `tests/authz/test_warehouse_scope.py` (reference scenario), `tests/isolation/test_warehouses_isolation.py`, the authorization and role matrices.

## Added and excluded warehouses (CR-104, D-086)
A unit scope (`scope_mode` ORG_UNIT) reaches the warehouses of the unit and below, including ones created later. The
assignment may also name warehouses to add (`extra_warehouses`) and to leave out (`excluded_warehouses`); a warehouse
cannot be in both. Nobody can add a warehouse they do not reach. An exclusion holds for that assignment only: scopes add
up (D-008), so another assignment of the same person can still reach the warehouse. Records that belong to the unit
rather than to a warehouse (audit history of the unit, requisitions made for it) stay visible by the unit.
