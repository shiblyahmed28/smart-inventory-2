# TODO: Smart Inventory

Status board. Update it at the end of every task (see the AGENTS.md doc-update matrix).
IDs: phase tasks `X.Y`, bugs `BUG-NNN`, change requests `CR-NNN`. Prompts: `docs/prompts/`.

## In progress
- [ ] CR-101..106 approved (2026-12-20, CR-101 choice a). Build order: 106, 104, 103, 105, 101, 102, each on `cr/NNN-<slug>` from `master`, merged and tagged `v1.1.0`, `v1.1.1`, …; push `master` and tags.
  CR-106 done (`v1.1.0`), CR-104 done (`v1.1.1`), CR-103 done (`v1.1.2`), CR-105 done (`v1.1.3`), CR-101 done (`v1.1.4`), CR-102 done (`v1.1.5`). All six change requests are released. Next: the BR fork (phase 0.1) in the BR repo.
  Left out of CR-101: pool/grade columns in the opening-stock import and the stock-balance report.

## Due now
- `/start-task 10.1` (purchase requisitions), when the owner asks.
- Human: VM address, SSH access and sub-domain for the demo deployment (8.7); add `APP_HOSTNAME`, `APP_PUBLIC_URL`, `APP_PORT` to `.env.example`.
- Upgrades: `sync_permissions` does not give new codes to the standard roles of existing organizations (found in the CR-101 browser check); only the demo seeder does.
- Still open from the reviews: split `report_selectors.py` (phase 8 N7, 14.1).
- Not decided: should receiving a transfer and inspecting a return ask for a scan when the item requires one (7.2)?
- Watch (8.5): `e2e/documents-phase6.spec.ts` failed once in three full runs: the location picked on a new stock out did not stick. Passed 12 of 12 on repeat; cause not found.
- Owner (optional): the phase 7 audit and review ran on Sonnet 5.5; CLAUDE.md asks for Opus.
- Human (production only): create the non-owner application database role and run `manage.py harden_privileges --role <role>` after each migrate (docs/DEPLOY.md, D-055).
- Owner (optional): this audit ran on Sonnet 5.5; CLAUDE.md asks for Opus for audits, so rerun `/audit-phase 4` after `/model opus` if you want that.
- Owner: confirm that missing the 3.5 "10,000 items in under 2 minutes" criterion is acceptable until `FUTURE(14.4)` (D-048 (10)).
- Human: add the new optional variables to `.env.example` (list under "Open from the phase 2 review").

## Status, gaps and fixes (end of phase 2, 2026-12-18)
**Phase 2 closed** (tag `phase-2`): audit CLEAN, review PASS WITH FIXES (fixed, D-043). Details below are from the phase 1 close and still apply.

### Phase 1 close
**Status:** phase 0 and phase 1 closed (tags `phase-0`, `v0.1.0`, `phase-1`). Checks green: `make check` (480 backend, 94 frontend), `make e2e` 15 passed, `make migrate-check`. Nothing pushed; CI has never run on a remote.

**Fixed in phase 1 (all with tests):**
- BUG-001 no not-allowed page · BUG-002 new browser ignored server preferences · BUG-003 re-seed left profiles without a unit.
- Review B1 role edits bypassed the can't-grant guard · B2 one organization's admin could take over a person shared with another · S1–S9 unit scope on cost centres/memberships/assignments, unit head must be a member, only a super admin deactivates an organization, `organizations.*` events, a deactivated membership grants nothing, production refuses the mock Keycloak adapter, TC-RBAC-07 corrected · re-review S1–S6 (inactive memberships elsewhere, membership deactivate/reactivate guards, tests, docs). See D-037, D-038 and `docs/reports/`.

**Open gaps (who and when):**
| Gap | Owner | When |
|---|---|---|
| Open pull request #1 (`master` into `main`): merge or close | owner | any time |
| Browser login has no MFA (D-029) | build | 14.x |
| ~~Warehouse scope in role edits and grants~~ built in 4.2 (D-051); the assignment editor chips come with 4.3 | build | 4.3 |
| Profile photo upload (`UserProfile.photo_path` is unused) | owner decides | on client request |
| Background/text colour and density styling in Preferences | owner decides | on client request |
| `UserProfile.org_unit` is one value per person (`FUTURE(13.2)`) | build | 13.2 |
| Only a super admin edits a role every holder of which is org-wide (e.g. `ORG_ADMIN`) | note | docs/modules/rbac.md |

**Closed after the phase 1 close (2026-12-18):** `.env.example` variables (added by the owner); DB unique constraint for duplicate active assignments (`rbac.0002`); events `organizations.org_unit.updated` and `organizations.membership.default_changed`; `orgadmin` seeded as a member of two organizations (TC-ORG-05 by hand, shared-user rules); `apply_scope` with no scope is by design for `ANY_MEMBER` reads (cost centres), documented. Still open: the audit app subscribes to the events (2.1); `AGENTS`-level items in the table above.

**Open from the phase 2 review (`docs/reports/review-phase-2.md`):**
| Item | Owner | When |
|---|---|---|
| `.env.example` lacks `EMAIL_ADAPTER`, `ADMIN_NOTIFICATION_EMAIL`, `KEYCLOAK_EVENTS_ADAPTER`, `FILE_STORAGE_ADAPTER`, `ATTACHMENTS_ROOT`, `GEOIP_DB_PATH` (all in DEPLOY.md) | human | before tag use |
| N3 SMTP call holds a row lock while sending | build | 13.x |
| N4 failed sign-ins with an unknown user name are visible to nobody (super-admin view of user-less events) | build | 14.x |
| N5 download link is relative; prefix the API base if a separate API origin is introduced | build | when needed |
| N7 number-series prefix can collide across document types | build | 13.3 |

## Next

### Phase 0 — Foundation · milestone `v0.1.0` — CLOSED 2026-12-17

### Phase 1 — Organizations, users and RBAC
- [x] Phase 1 close: audit + review + tag `phase-1` (2026-12-18)

### Phase 2 — Audit, settings and notifications
- [x] Phase 2 close: audit + review + tag `phase-2` (2026-12-18)

### Phase 3 — Master data
- [x] 3.4 Screens: master data and setup checklist (2026-12-18)
- [x] 3.5 Excel import / export with dry-run (2026-12-18)
- [x] 3.6 Phase 3 manual tests and docs check (2026-12-18)
- [x] Phase 3 close: audit CLEAN + review (FAIL then PASS after fixes, `docs/reports/review-phase-3.md`) + tag `phase-3` (2026-12-18)

### Open TBD from 4.1 and 4.2 (collected 2026-12-18; each also carries a `FUTURE(<id>)` comment in code where it applies)
| Item | Owner | When |
|---|---|---|
| Editor for a role's default scope and default warehouse list (the API takes `default_warehouses`; the role page lists it read-only since 4.4; no screen edits a role's default scope at all) | owner decides | no prompt owns it |
| Putaway uses the policy's default location; pick uses the pickable / receivable flags | build | 12.1, 11.1 |
| API to set warehouse-level and item-level setting overrides (tables exist; `SettingValue.warehouse_id` / `item_id`) | owner decides | no prompt owns it |
| Warehouse events (created, moved, deactivated) are not published yet | build | when a consumer needs them |
| 10,000-item import takes about 10 minutes, not under 2 (D-048 (10)) | owner decides | `FUTURE(14.4)` |

### Phase 4 — Warehouses
- [x] 4.1 Warehouses, location levels, location tree, capacity (backend) (2026-12-18)
- [x] 4.2 Warehouse scope completion, team, item-warehouse policies (2026-12-18)
- [x] 4.3 Screens: warehouses, location tree, team, policies (2026-12-18)
- [x] 4.4 Phase 4 manual tests and docs check (2026-12-18)
- [x] Phase 4 audit (2026-12-18): CLEAN after fixes, see `docs/reports/audit-phase-4.md`
- [x] Phase 4 close (2026-12-18): review FAIL, then PASS WITH FIXES, all fixed (D-054); tag `phase-4`. See `docs/reports/review-phase-4.md`

### Phase 5 — Inventory engine
- [x] 5.1 Ledger models, statuses, triggers and constraints (2026-12-18, D-055)
- [x] 5.2 Posting service: atomic, locked, idempotent, reversible (2026-12-18, D-056)
- [x] 5.3 Valuation: weighted average, FIFO, specific identification (2026-12-18, D-057)
- [x] 5.4 Lots, serialized units with OIDs, identifier abstraction (2026-12-18, D-058)
- [x] 5.5 Stock enquiry, ledger, bin card and reverse APIs (2026-12-18, D-059)
- [x] 5.6 Screens: stock enquiry, ledger viewer, item stock tab (2026-12-18, D-060)
- [x] 5.7 Phase 5 manual tests and docs check (2026-12-19)
- [ ] Backlog (phase 7 review): scan and REQUIRED check on transfer receiving; one query for all scanned values of a large required posting.
- [x] Phase 7 close: audit CLEAN + review PASS WITH FIXES (fixed) + tag `phase-7` (2026-12-19)
- [x] Phase 7 audit (2026-12-19): CLEAN after fixes, see `docs/reports/audit-phase-7.md`
- [x] Phase 5 audit (2026-12-19): CLEAN after fixes, see `docs/reports/audit-phase-5.md`
- [x] Phase 5 close (2026-12-19): review PASS WITH FIXES, the five "should fix" items fixed (D-061); tag `phase-5`. See `docs/reports/review-phase-5.md`

### Phase 6 — Stock documents and transfers
- [x] Phase 6 close: audit, review, tag `phase-6` (2026-12-19)

### Phase 7 — Barcode, QR and scanning
- [x] 7.1 Barcode/QR generation and label printing (2026-12-19, D-069). Left TBD: ZPL Bangla font and paper test with a real printer and scanner.
- [x] 7.2 Scan input, camera scanner and scan resolve (2026-12-19, D-070). Left TBD: real scanner and phone camera test; scan box on transfer receiving and return inspection.
- [x] 7.3 Identification policies (Disabled / Optional / Required) (2026-12-19, D-071)
- [x] 7.4 Mass stock in / out sessions and PWA scan screens (2026-12-19, D-072). Left TBD: offline queue (FUTURE); install and camera on a real phone.
- [x] 7.5 Phase 7 manual tests and docs check (2026-12-19). Not run: TC-SCN-05/06/07 (USB or Bluetooth scanner, phone camera), TC-MAS-05 (install on a phone).

### Phase 8 — Dashboards, reports and v1.0 release · milestone `v1.0.0`
- [x] 8.1 Dashboard engine (backend) (2026-12-19, D-073). Left TBD: item and location filters; screens (8.2)
- [x] 8.2 Screens: dashboards (2026-12-19, D-074). A screen for role default layouts was added after phase 9
- [x] 8.3 Report engine: formats, column selection, access, background runs (2026-12-19, D-075). Left TBD: clean-up of report files (14.2); screens (8.4); production must give backend and worker one attachments volume (8.7)
- [x] 8.4 Screens: report list and runner (2026-12-19, D-076). A screen for report access was added after phase 9. Export buttons on other list pages (8.5)
- [x] 8.5 Standard report pack: 15 reports and export buttons on the list pages (2026-12-19, D-077). The issues-register filters were added by the phase 8 audit
- [x] 8.6 Monthly snapshots, statement e-mail, header search (2026-12-19, D-078). Left TBD: statement files are never cleaned up (14.2); advanced search (13.4)
- [x] 8.7 v1.0.0: demo data, demo script, production stack (2026-12-19, D-079). **Pending: the VM deployment** (needs access). Left TBD: non-owner database role with `harden_privileges` in production, image digests, nightly backups (14.x)
- [x] 8.8 Phase 8 manual tests and docs check (2026-12-20). Left TBD: a hand walk in a real browser by a person
- [x] Phase 8 closed (2026-12-20): audit CLEAN, review fixed, tags `phase-8` and `v1.0.0`. The VM deployment is still pending

### Phase 9 — Approvals, requisitions and custody
- [x] 9.1 Generic approval engine (2026-12-20, D-080). Left TBD: screens and timeline (9.2); until then a transfer or
  adjustment with more than one step is followed only by its own buttons and the notifications
- [x] 9.2 Screens: approvals inbox, timeline, chain designer (2026-12-20). Left TBD: handing an approval to someone else
  (delegation) is in the API only, with no button (button added after phase 9)
- [x] 9.3 Requisitions and entitlements (backend) (2026-12-20, D-081). Left TBD: an approver cannot lower a quantity yet (9.5);
  requisition reports and the pending-requisitions dashboard count (9.5)
- [x] 9.4 Reserve on approval, issue against requisition, collection, handover (2026-12-20, D-082). Left TBD: SMS code (13.5),
  editable note template (13.3), screens (9.5)
- [x] 9.5 Screens: requisitions, store queue, collection (2026-12-20). Left TBD then: a screen for entitlement rules (added after phase 9)
- [x] 9.6 Custody of returnable items (2026-12-20, D-083). Left TBD: whether a hand-over needs approval; goods issued
  before 9.6 have no custody record
- [x] 9.7 Phase 9 manual tests and docs check (2026-12-20)
- [x] Phase 9 close: audit, review, tag `phase-9` (2026-12-20)

### Phase 10 — Procurement-lite
- [ ] 10.1 Purchase requisitions
- [ ] 10.2 Purchase orders with revisions
- [ ] 10.3 Goods receipt against PO, inspection, supplier returns (backend)
- [ ] 10.4 Screens: goods receipt, inspection, supplier returns
- [ ] 10.5 Phase 10 manual tests and docs check
- [ ] Phase 10 close: audit + tag `phase-10`

### Phase 11 — Outbound dispatch
- [ ] 11.1 Dispatch orders, picking, packing, challan, proof of delivery (backend)
- [ ] 11.2 Screens: dispatch, pick/pack on phone, challan, POD
- [ ] 11.3 Phase 11 manual tests and docs check
- [ ] Phase 11 close: audit + tag `phase-11`

### Phase 12 — Warehouse operations
- [ ] 12.1 Putaway rules and suggestions
- [ ] 12.2 Physical audit / stock verification and cycle counts (backend)
- [ ] 12.3 Screens: audit planning, counting on phone, variance review
- [ ] 12.4 Damage, quarantine, condemnation and disposal
- [ ] 12.5 Gate pass with scan verification
- [ ] 12.6 Phase 12 manual tests and docs check
- [ ] Phase 12 close: audit + tag `phase-12`

### Phase 13 — Integration and customization · milestone `v1.4.0`
- [ ] 13.1 External REST API, ID mappings, webhooks
- [ ] 13.2 Accounting journal export and employee sync
- [ ] 13.3 Print templates and numbering administration
- [ ] 13.4 Industry profiles, advanced search, report subscriptions, group reports
- [ ] 13.5 SMS channel and SMS one-time codes
- [ ] 13.6 Phase 13 manual tests and docs check
- [ ] Phase 13 close: audit + tag `phase-13`

### Phase 14 — Production hardening and pilot · milestone `v1.5.0`
- [ ] 14.1 Performance at target scale
- [ ] 14.2 Security review (OWASP ASVS L2)
- [ ] 14.3 Operations: backups, monitoring, upgrades, offline bundle
- [ ] 14.4 Pilot deployment, UAT, manuals, v1.5.0
- [ ] 14.5 Upgrade to Django 6.2 LTS *(optional)*
- [ ] Phase 14 close: audit + tag `phase-14`

### Phase 15 — AI and intelligence · milestone `v1.6.0`
- [ ] 15.1 Statistical forecasting, reorder suggestions, anomalies (backend)
- [ ] 15.2 Screens: AI insights
- [ ] 15.3 Local LLM assistant with read-only tools
- [ ] 15.4 AI evaluation set and model choice
- [ ] Phase 15 close: audit + tag `phase-15`

### Phase 16 — Hardware: RFID and BLE (optional) · milestone `v1.7.0`
- [ ] 16.1 Hardware adapter layer and simulators *(optional)*
- [ ] 16.2 RFID zone tracking and location mismatch *(optional)*
- [ ] 16.3 BLE asset tracking *(optional)*
- [ ] Phase 16 close: audit + tag `phase-16`

### Phase 17 — Platform extraction (optional) · milestone `v2.0.0`
- [ ] 17.1 Reusable platform core packages *(optional)*
- [ ] Phase 17 close: audit + tag `phase-17`

## Backlog / later phases
- [ ] Bangladesh Railway edition — separate project after this product is complete (D-021)
- [ ] Flutter mobile app on the same API (D-018)
- [ ] Offline scanning queue for the PWA (FUTURE in 7.4)
- [ ] Landed cost / revaluation procedure (FUTURE in 5.3)

## Bugs
| ID | Title | Steps / expected / actual | Status |
|----|-------|---------------------------|--------|
| BUG-001 | No "not allowed" page on an admin URL | A user without the permission opened `/admin/roles`: expected a not-allowed page, got an API error state | FIXED 1.6 (`RequirePermission`) |
| BUG-002 | New browser ignored server preferences | First sign-in on an empty browser kept the default theme/language | FIXED 1.6 (`PreferencesSync`) |
| BUG-003 | Demo profiles had no organization unit after re-seed | `nazrul` saw no users | FIXED 1.6 (accounts seeder) |
| BUG-004 | Organization page showed a stale disabled "Logo" field with the raw attachment id and "arrives with the files module" | 2.4 added a `logo` object to `organizations.json` over the old `logo` string and left the old field in place; found in 2.5 by reading the page | FIXED 2.5 (field and `logoNote` removed; `organizations.test.tsx` "OrganizationPage logo (BUG-004)") |
| BUG-005 | A parent that got its first child stayed folded in the location tree, so the new place could not be seen | Found by TC-WH-03/05 in 4.4: Add inside selected on a place with no children; expected the child in view, got a folded parent | FIXED 4.4 (`expandedKeys` / `folded` in `LocationsTab.tsx`); regression tests: e2e `phase4-cases.spec.ts` TC-WH-03/05, vitest `warehouses.test.tsx` "shows the new child at once…" (added in the phase 4 audit) |
| BUG-006 | e2e TC-WH-13 fails once the demo organization has more than 25 custom fields: the new warehouse field is on page 2 of the list | Every e2e run leaves a deactivated field behind; warehouse fields sort last. Found in the 5.2 e2e run (30 fields, the new one 30th; 40 of 41 specs passed). The field itself is saved correctly | FIXED 5.6 (the test filters the list to active warehouse fields) |
| BUG-007 | The search box on the Custom fields screen does nothing | `/admin/custom-fields`: type a code and press Enter; expected a shorter list, the list is unchanged (`/custom-fields/` has no `search_fields`). Found while fixing BUG-006 (read from the code, not tried in the browser) | FIXED 6.8 (`search_fields` named columns the table lacks: the call was a 500) |
| BUG-008 | The row count under list tables ("10 rows") stays in Latin digits while the table shows Bangla digits | Open `/stock` with Bangla selected and Bangla digits on; the shared `DataTable` passes a number straight to `table.total`. Seen in the phase 5 audit screenshots | FIXED 6.8 (`DataTable` pager follows the language) |

## Change requests
| ID | Title | Requested by / date | Status | Doc |
|----|-------|---------------------|--------|-----|
| CR-101 | Stock pool and grade on the ledger | BR edition (Shibly), 2026-12-17 | done (v1.1.4) | `docs/change-requests/CR-101-stock-pool-grade.md` |
| CR-102 | Six stock states | BR edition (Shibly), 2026-12-17 | done (v1.1.5) | `docs/change-requests/CR-102-six-stock-states.md` |
| CR-103 | Unit display formats (feet-inches) | BR edition (Shibly), 2026-12-17 | done (v1.1.2) | `docs/change-requests/CR-103-uom-display-format.md` |
| CR-104 | Scope by unit subtree: extra and excluded warehouses | BR edition (Shibly), 2026-12-17 | done (v1.1.1) | `docs/change-requests/CR-104-scope-subtree-auto.md` |
| CR-105 | Approval engine extensions | BR edition (Shibly), 2026-12-17 | done (v1.1.3) | `docs/change-requests/CR-105-approval-engine-extensions.md` |
| CR-106 | Number series patterns and Bangla digits | BR edition (Shibly), 2026-12-17 | done (v1.1.0) | `docs/change-requests/CR-106-number-series-patterns.md` |

## Done
- [x] 6.8 Phase 6 manual tests and docs check (2026-12-19). TC-DOC, TC-TRF, TC-ROR and TC-SCOPE-03 PASS; BUG-007 and BUG-008 fixed; openapi.yaml regenerated.
- [x] 6.7 Reorder events, expiry alerts, low-stock notifications (2026-12-19, D-067). Left TBD: purchase requisition from a warning (10.1).
- [x] 6.6 Transfer screens (2026-12-19). Left TBD: gate pass (12.5).
- [x] 6.5 Reservations and transfers with in-transit, backend (2026-12-19, D-066). Left TBD: screens (6.6); multi-step approval (9.1); partial shipment of one transfer; reserving the contents of a parent unit.
- [x] 6.4 Screens for the five stock documents, warehouse Stock tab, capacity meter (2026-12-19). Left TBD: scanning (7.2); print templates (13.3); weight and volume use stays unknown while items carry neither.
- [x] 6.3 Returns with inspection, adjustments, status changes, backend (2026-12-19, D-065). Left TBD: screens (6.4); returns not matched to the original issue; disposal of scrap-pending (12.4); approval engine (9.1). No browser walk: no screens.
- [x] 6.2 Stock in and stock out documents, backend (2026-12-19, D-064). Left TBD: screens (6.4); approval (9.1); issue against a requisition (9.4); GRN (10.3); scanning (7.2); choosing an organization's own issuable status has no picker yet (6.4). No browser walk: no screens in this sub-phase.
- [x] 6.1 Opening stock, manual and Excel (2026-12-19, D-063). Left TBD: the import posts each row once to check it, so large files are slow (14.4); the screen takes 500 lines per posting; a refusal on a line is in the general Bangla wording; demo opening stock only on request.
- [x] 5.7 Phase 5 manual tests and docs check (2026-12-19). TC-LED-01..31 PASS (01-15 live, 16-31 by the automated tests). Left TBD: BUG-007 (phase 3 screen, open); location occupancy is not shown.
- [x] 5.6 Stock screens (2026-12-18, D-060). Left TBD: export buttons (8.4); "below reorder point" filter (moved to 8.5; the Low stock screen of 6.7 lists such items); picker for an organization's own statuses; more than 200 direct children of one unit (8.4); QtyInput is used first by the 6.x documents; no demo stock until 6.1.
- [x] 5.5 Read APIs and reversal (2026-12-18, D-059). Left TBD: screens (5.6); export of the enquiry and reports (8.x); reversing a transaction owned by a stock document (6.x).
- [x] 5.4 Lots, units, identifiers (2026-12-18, D-058). Left TBD: screens (5.6) and documents that pick lots and serials (6.x); labels and scanning (7.x); hardware detection (16.x); lot expiry alerts and FEFO picking are not built.
- [x] 5.3 Valuation (2026-12-18, D-057). Pools, FIFO layers, `/item-valuations/`, value checks in `ledger_verify`, method and scope locked after the first posting. Left TBD: lot / unit foreign keys and "a lot is required" under SPECIFIC (5.4); stock screens must show on hand x average cost, not `balance.value` (5.5, 5.6); whether opening stock requires a cost (6.1); landed cost and revaluation (FUTURE).
- [x] 5.2 Posting service (2026-12-18, D-056). `post_transaction()` / `reverse_transaction()`, `ledger_verify`, single-writer guards, concurrency and property tests. No API or screens. Left TBD: valuation (5.3); lot required, quantity 1 per serialized unit, parent units (5.4); **callers must check permission and warehouse scope** (5.5 reverse API, 6.x documents); reservations consume `reserved` (6.5); identification policy (7.3).
- [x] 5.1 Ledger models, statuses, triggers and constraints (2026-12-18, D-055). `apps/inventory`: statuses and adjustment reasons per organization, transactions, lines, movements, balances; triggers (movements append-only, POSTED transactions change only to REVERSED, lines frozen with their header) and balance CHECKs; setting `inventory.allow_negative_stock`; three event types; `harden_privileges` (N1); "no stock, no deactivation" for warehouses and locations. Left TBD: `lot_id` / `unit_id` become FKs in 5.4; valuation columns in 5.3; the valuation-method lock (`FUTURE(5.1)` in `core/organizations/models.py`) belongs to 5.3.
- [x] 4.4 Phase 4 manual tests and docs check (2026-12-18, D-053). `docs/MANUALS.md` TC-WH-01..16 (run live in `e2e/phase4-cases.spec.ts`, rest cited from pytest and vitest), TC-SCOPE-01, 02, 04, 05, 06 PASS; TC-SCOPE-03 waits for stock (6.7). Gaps fixed: custom fields on warehouses (form, page, API, import and export, audit), a new child in a folded parent was out of view, the role page lists default warehouses, a vitest for type rules, e2e made robust against the paged list, `docs/openapi.yaml` regenerated. Left TBD: see the table above (all need stock or a later prompt, or the owner).
- [x] 4.3 Screens: warehouses, location tree, team, policies (2026-12-18, D-052). `features/warehouses`: list, warehouse page with Locations (tree, drag and Move, add, add many with check-then-create, capacity), Team (read-only from the assignments), Item policies (inline edit, type rules) and History tabs, location level names page, "Warehouse not found" for an out-of-scope address; `WarehousePicker` and `LocationTreeSelect`; the assign dialog offers the scope Warehouses and chips show warehouse codes; setup checklist counts warehouses and locations; menu entry needs `warehouses.warehouse.view`. i18n en + bn, four themes, 360 px checked in a browser. Left TBD: role default warehouse list screen (13.2), warehouse custom fields (owner decides), capacity-use meter (6.4), `FUTURE(5.1)` stock checks on deactivation.
- [x] 4.2 Warehouse scope completion, team, item-warehouse policies (2026-12-18, D-051). `Scope.warehouse_ids` now holds every warehouse reached (named lists on roles and assignments, the warehouses under an ORG_UNIT scope, also ones added or moved later); `RoleWarehouseScope` / `RoleAssignmentWarehouse` (migration `rbac.0003`), the can't-grant guard compares warehouses, warehouse-owned querysets filter by `warehouse_field`; `/warehouses/{id}/team/`; `ItemWarehousePolicy` + `ItemTypeWarehouseRule` with `is_item_allowed` (migration `warehouses.0002`, permission `warehouses.policy.manage`); import kinds WAREHOUSE and LOCATION (`imports.0003`); demo WH-A/B/C with trees, six policies and the demo users' warehouses; reference scenario (visibility parts) automated in `tests/authz/test_warehouse_scope.py`. Left TBD: screens, assignment-editor chips and warehouse custom fields (4.3); "no stock" checks on deactivation (5.1); `ensure_item_allowed` called by posting (5.2); reorder alerts read the policy levels (6.7); stock parts of the reference scenario (6.7, 8.5); location barcode (7.1); putaway uses the default location (12.1); API for warehouse-level setting overrides (no prompt owns it). No events are published yet.
- [x] 4.1 Warehouses, location levels, location tree, capacity (backend) (2026-12-18, D-050). `apps/warehouses`: warehouses with four system locations each, org-wide and per-warehouse level names (default Zone > Aisle > Rack > Shelf > Bin), the location tree with unique full codes, cycle-safe moves, bulk creation (60 rows in a call; 50+ tested), `can_post_to` / `ensure_can_post_to` and `capacity_check` / `ensure_capacity` for the posting service, endpoints `/warehouses/`, `/locations/` (+ `bulk`, `move`), `/warehouses/{id}/locations/`, `/location-levels/`, migration `warehouses.0001`, permissions `warehouses.warehouse.view/create/edit` and `warehouses.location.manage`, settings `inventory.capacity_check` and `warehouses.maintenance_receipts`. Left TBD: WAREHOUSES scope, team and policies, demo warehouses (4.2); screens and custom fields on warehouses (4.3, `FUTURE(4.3)`); "no stock" checks before deactivating (5.1); location barcode (7.1). Also fixed a flaky masterdata test (`test_the_planner_chooses_the_trigram_index...`: the planner counted the unflushed GIN pending list, so the result depended on autovacuum; setup now calls `gin_clean_pending_list`). Observation: the Swagger page at `/api/docs/` rendered blank in the browser (not investigated; `/api/schema/` serves the new routes).
- [x] Phase 3 close (2026-12-18): audit CLEAN, review FAIL → fixed → PASS (formula text in exports, one bad cell no longer fails a job, a commit never runs twice, job visibility by kind, template permission; D-048 (12)); `make check` 1595 backend + 172 frontend tests on 8 cores (D-049), `make e2e` 31 passed, `make migrate-check` OK. Tag `phase-3`.
- [x] 3.6 Phase 3 manual tests and docs check (2026-12-18). 15 master data and 11 import cases (TC-MD, TC-IMP) in MANUALS.md, five walked live in the browser (`phase3-cases.spec.ts`), the rest tied to named tests; doc drift fixed. Known gap carried: 10,000-item import speed (D-048 (10)).
- [x] 3.5 Excel import / export with dry-run (2026-12-18, D-048). Nine kinds (units, conversions, categories, item types, brands, manufacturers, items, suppliers, receivers) with templates, exports, a dry-run check, two modes, error files, "already imported" warning, job history and the `/admin/imports` wizard. **Deviation: 10,000 items take about 10 minutes, not under 2 (D-048 (10)).** Left TBD: warehouses and locations as kinds (4.2); opening stock import (6.1); batch-aware services for speed (phase 14).
- [x] 3.4 Screens: master data and setup checklist (2026-12-18, D-047). Screens for units and conversions, categories (drag to move), item types, brands, manufacturers, items (list, page with tabs, form with custom fields), custom fields, suppliers, receivers, a setup checklist, and `ItemPicker` / `SupplierPicker` / `PartyPicker`. Items and suppliers accept attachments. Left TBD: import (3.5); the Stock tab (5.3); warehouses and opening stock on the checklist (4.3, 5.4); label printing (5.x).
- [x] 3.3 Suppliers and receiver parties, backend (2026-12-18, D-046). Left TBD: screens (3.4); supplier evaluation (10.x); documents call `party_for` / `*_for_document` from 5.x, 9.x, 10.x. Observation: the 3.1/3.2 `set_*_active` services save the caller's copy of the row (a stale copy could overwrite a concurrent change); 3.3's do not. Worth aligning in a later review.
- [x] 3.2 Items / SKU and custom fields, backend (2026-12-18, D-045). Left TBD: item screens (3.4); import (3.5); `has_movements` is set by posting (5.2); custom field values for suppliers (3.3), warehouses (4.1), lots and units; ITEM-level settings (4.2); hiding `standard_cost` by value permission (8.1).
- [x] 3.1 UOM, conversions, categories, item types, brands, manufacturers (2026-12-18, D-044). Left TBD: item-specific conversion rules and the item permissions (3.2); screens (3.4); `decimals_allowed` is enforced when stock is posted (5.2).
- [x] Docs, mockup and prompt pack created (2026-12-16)
- [x] 2.5 Phase 2 manual tests and docs check (2026-12-18). 33 cases run (TC-AUD-01..12, TC-SET-01..10, TC-NTF-01..10, TC-UI-01); BUG-004 fixed; stale `FUTURE(2.x)` markers and docs corrected. Left TBD: TC-AUD-09 not run as SQL on the dev database (automated only); saving an SMTP password live needs `FIELD_ENCRYPTION_KEY` in the dev `.env` (human)
- [x] 2.4 Screens: audit, sessions, Master Settings, notifications (2026-12-18, D-042). Left TBD: numbering preview and history (13.3); SMS settings (13.5); the organization brand colour is not yet applied to everyone's theme (owner decides); attachment and history panels on the detail pages of later modules (each module adds them)
- [x] 2.3 Notification engine and e-mail configuration (2026-12-18, D-041). Left TBD: screens and the bell (2.4); warehouse recipient lists (4.2); SMS (13.5); real Gmail sending needs the app password in the server's `.env` (human); `.env.example` could list `EMAIL_ADAPTER` and `ADMIN_NOTIFICATION_EMAIL` (human)
- [x] 2.2 Master Settings registry, module flags, terminology, number series (2026-12-18, D-040). Left TBD: screens and reading `org.date_format` / `org.bangla_digits` / terminology in the UI (2.4); warehouse and item overrides through the API (3.2, 4.2); numbering administration (13.3)
- [x] 2.1 Audit log, login history, sessions, force logout, attachments (backend) (2026-12-18, D-039). Left TBD: screens (2.4); logo wiring to `logo_path` (2.4); attachment size/types move to Master Settings (2.2); virus scan (14.2); S3 storage (14.3); posting audit (5.2); `.env.example` could list the 4 new optional variables from DEPLOY.md (human)
- [x] 0.1 Repo scaffold, Docker Compose, Makefile, CI (2026-12-17). Left TBD: CI run on a real remote (no remote yet); host ports are configurable because 8080/8081/8025 can clash (D-026)
- [x] 0.2 Backend skeleton and shared core (2026-12-17). Left TBD: `FIELD_ENCRYPTION_KEY` is empty in `.env` (needed from 0.5/2.3; `openssl`/Fernet key); worker/beat still placeholders until 0.5; `docs/openapi.yaml` is nearly empty until endpoints exist
- [x] 0.3 Keycloak identity: realm as code, JWT, JIT users (2026-12-17). Left TBD: email-OTP not wired into the browser flow (D-029); realm redirect URIs for the demo/production host (8.7); `deploy/scripts/kc-dev-user.sh` is dev-only
- [x] 0.4 Frontend shell from the mockup, login, themes, i18n (2026-12-17). Left TBD: JetBrains Mono not bundled (no screen needs it yet); Light primary contrast 3.98:1 is a mockup value; e2e test user comes from kc-dev-user.sh until seed_demo (0.5)
- [x] 0.5 Celery, seed_demo framework, email smoke test, tooling (2026-12-17). Left TBD: CI never ran on a remote; pre-commit not installed here (hook commands tested by hand); `.env.example` could not be edited by the agent: add KEYCLOAK_ADMIN_ADAPTER / SEED_DEMO_PASSWORD / MAILPIT_API_URL lines (all optional); Django `EMAIL_*` → `MAILERS` in 2.3
- [x] Phase 0 closed (2026-12-17): audit CLEAN, review PASS (docs/reports/). Carried to later: CI never ran on a remote; add 3 optional vars to `.env.example` (human); realm per-environment URIs, compose hardening and `make check` + migrate-check/openapi drift in 8.7; MFA wiring (D-029)
- [x] 1.1 Organizations, org units, fiscal years, memberships (backend) (2026-12-18). Left TBD: memberships of the demo users are not seeded yet (FUTURE(1.3), needs the local user rows); permissions are super-admin-only writes until 1.4; `.env.example` still needs the 3 optional vars from 0.5
- [x] 1.2 Users, profiles, employees, preferences, Keycloak admin adapter (2026-12-18). Left TBD: demo-user memberships and `employee.user` links wait for first sign-in (re-run `make seed`; roles in 1.3); invitation/reset mails depend on the realm SMTP (Mailpit in dev); `.env.example` still needs `KEYCLOAK_ADMIN_ADAPTER`, `SEED_DEMO_PASSWORD`, `MAILPIT_API_URL`
- [x] 1.3 RBAC engine: permission registry, roles, scoped assignments (2026-12-18). Left TBD: warehouse lists and the warehouse part of the can't-grant guard (4.2); no API or DRF classes yet (1.4); only codes of existing apps are registered, default roles are topped up as later apps register theirs
- [x] 1.4 Enforce permissions everywhere, /me permissions, authorization matrix (2026-12-18). Left TBD: warehouse-owned scope (`warehouse_field`) with 4.2; screens use `useCan()` from 1.5; only codes of existing apps exist
- [x] 1.5 Screens: organization, users, employees, roles, preferences (2026-12-18). Left TBD: background/text colours in Preferences, applying the organization brand colour to all themes, logo upload (2.1), density styling, warehouse scope chips (4.3), sessions tab (2.4)
- [x] 1.6 Phase 1 manual tests and docs check (2026-12-18). Fixed BUG-001 (no not-allowed page), BUG-002 (new browser ignored server preferences), BUG-003 (seeder left profiles without a unit). Left TBD: TC-ORG-05 only by vitest (no seeded multi-organization user)
- [x] Phase 1 closed (2026-12-18): audit CLEAN, review PASS WITH FIXES then fixed (B1, B2, S1-S9, re-review S1-S6; D-037, D-038). Carried to later: warehouse-scope containment in role edits/grants (4.2); org logo upload (2.1); bg/text colour and density styling (owner decides); `UserProfile.org_unit` per membership (FUTURE 13.2); `.env.example` needs `KEYCLOAK_ADMIN_ADAPTER`, `SEED_DEMO_PASSWORD`, `MAILPIT_API_URL` (human); audit app subscribes to `accounts.*`, `rbac.*`, `organizations.*` events (2.1); no seeded user in two organizations
