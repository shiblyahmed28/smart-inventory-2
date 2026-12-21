# Manual testing and demo guide: Smart Inventory

> ⚠️ The credentials below are **demo/test only**. `seed_demo` creates them in the **dev/demo Keycloak realm**.
> Never use them on a client production server, and never put real or production passwords in this file.
> Real secrets live in `.env`.
> In development the demo users sign in with username + password only: TOTP/email-OTP is not wired into the browser login yet (D-029, a later sub-phase makes it a per-organization choice). Run `make seed` once; it is safe to run again (users that exist are left as they are).

## Demo credentials (dev/demo realm only)
| Role | Username | Email (fake) | Password | Scope | What they can do |
|------|----------|--------------|----------|-------|------------------|
| Super Admin | superadmin | superadmin@demo.invalid | Demo@12345 | system | everything |
| Organization Admin | orgadmin | orgadmin@demo.invalid | Demo@12345 | Spectrum Demo Ltd. (all) | users, roles, settings, masters, reports |
| Store In-Charge | nazrul | nazrul@demo.invalid | Demo@12345 | Head Office unit (WH-A, WH-C) | all stock operations, approvals |
| Store Keeper | abul | abul@demo.invalid | Demo@12345 | WH-A | stock in/out, transfers, labels, scanning |
| Store Keeper | moinal | moinal@demo.invalid | Demo@12345 | WH-A | same as Abul |
| Store Keeper | hossain | hossain@demo.invalid | Demo@12345 | WH-B | same, WH-B only |
| Store Keeper | kamrul | kamrul@demo.invalid | Demo@12345 | WH-B | same, WH-B only |
| Supervisor | sumi | sumi@demo.invalid | Demo@12345 | WH-A + WH-B | view stock/reports, approve requisitions |
| Requisitioner | rahima | rahima@demo.invalid | Demo@12345 | Accounts Section | create own requisitions |
| Management | mgmt | mgmt@demo.invalid | Demo@12345 | whole organization | management dashboard, valuation |
| Gate Guard | guard | guard@demo.invalid | Demo@12345 | WH-A | verify gate passes |
| (second org) Org Admin | demo2admin | demo2admin@demo.invalid | Demo@12345 | DEMO-2 org only | used to prove organization isolation |

URLs: see `docs/DEPLOY.md`. Emails in dev arrive in Mailpit (http://localhost:8025 unless `MAILPIT_HOST_PORT` in `.env` moves it). Confirmed in 0.5: `seed_demo` creates exactly these 12 users in Keycloak (email `<username>@demo.invalid`, first name = username, last name = role); `orgadmin`, `abul` and `demo2admin` sign in through the browser (Playwright `seeded-users.spec.ts`). `orgadmin` is also a member of DEMO-2 (no role there; default stays Spectrum), the one person in two organizations. Since 1.3 `make seed` also creates their local user rows, their organization membership and role assignment (the Scope column; the warehouse parts WH-A/B/C arrive with 4.2), the standard roles of both organizations and the 20 + 11 employees. Since 3.1 `make seed` also creates, in both organizations, 13 units with six conversions, a category tree with SKU prefixes and three item types (see `docs/modules/masterdata.md`). Since 3.2 it also creates about 215 demo items per organization with Bangla names (A4 paper, ball pen, toner cartridge, laptop, ONU router, copper cable, register book, stapler and their variants) and three custom fields (`warranty_months` for assets, `grade`, `pack_note`). Try: `GET /api/v1/items/?search=কাগজ`, `?search=PL-0003` (legacy code), `?category=<id>`, `?cf.grade=A` as `orgadmin`. Since 3.3 it also creates 15 suppliers per organization (try `GET /api/v1/suppliers/?search=পদ্মা`), a party for every organization unit and employee, five customers or sites, two contractors and one external person (`GET /api/v1/parties/?search=rahim`, `?party_type=CUSTOMER`). Since 3.4 the screens are there (sign in as `orgadmin`): Items, Categories, Item types, Units, Brands, Manufacturers, Suppliers, Receivers, and under Administration Custom fields and the Setup checklist (`/admin/setup`). Search Items for `কাগজ` to see the Bangla search; the manual test cases for phase 3 come with 3.6. Since 3.5 `orgadmin` also has Excel import / export (Administration › Excel import / export, or the button on the Items page): download the template for Units, add a row under the grey example row, upload it, read the preview (nothing is saved yet), then Import now; upload the same file again to see the "already imported" warning and "No change". Export the current Items and upload that file back: every row says "No change". A file with a wrong cell shows the cell and a message in English or Bangla and offers the error file. Since 4.1 the API has warehouses, locations and location levels (`/api/v1/warehouses/`, `/locations/`, `/location-levels/`; see `docs/modules/warehouses.md`). Since 4.2 `make seed` also creates WH-A Central Store and WH-C Sylhet Site (Head Office) and WH-B Chattogram Depot (Chattogram Region) with small location trees (`A-01-R2-S3`) and six item policies in WH-A, and gives the demo users their warehouses: Abul and Moinal WH-A, Hossain and Kamrul WH-B, Sumi WH-A + WH-B, the guard WH-A, Nazrul A and C through Head Office. Since 4.3 the screens are there: Master data › Warehouses (list, then a warehouse with the tabs Locations, Team, Item policies and History; "Level names" button for the level names). Sign in as `orgadmin` to add a warehouse and use "Add many" for locations (for example prefix Z, from 1 to 50, 2 digits: 50 locations); sign in as `abul` to see only WH-A (WH-B by its address says "Warehouse not found"), as `sumi` for WH-A and WH-B, as `nazrul` for WH-A and WH-C (TC-SCOPE-01/02/05/06). Users > a person > Assign role now has the scope "Warehouses". The manual test cases for phase 4 are TC-WH-01..19 and TC-SCOPE-* (Warehouses, below). Nazrul also holds `warehouses.location.manage` and `warehouses.policy.manage`. To check one: `docker compose exec backend python manage.py shell` then `selectors.effective_scope(user, org, "users.user.view")` from `core.rbac`.

Since 5.6 the menu has **Stock enquiry** (tabs Stock, Ledger, Lots) and the item page has Stock and Ledger tabs. There is no demo stock until 6.1, so the lists start empty. `make e2e` posts a little test stock of its own (`e2e/stock-phase5.spec.ts`); ledger rows cannot be deleted, so run it only against a dev or test database, and `make seed a="--reset"` will no longer work on that database (recreate it instead). The manual test cases for phase 5 are TC-LED-01..31 (Ledger and stock enquiry, below).

## Super admin bootstrap (empty database)
1. `make up && make migrate` (Keycloak and the database must be running).
2. `docker compose --profile dev exec backend python manage.py create_super_admin --email <real address> --username <name> --name "<Full Name>"` (on a server: `docker compose exec backend python manage.py create_super_admin ...`).
3. The command prints a one-time temporary password **once**. Sign in with it; Keycloak forces a new password immediately. Nothing stores it, and the command cannot show it again (run it with another username if it is lost, or use Keycloak's "forgot password").
4. As super admin, create the organization (`POST /api/v1/organizations/`), add yourself or others as members, then create users (`POST /api/v1/users/` with `X-Organization-Id`): each new user gets an e-mail link to choose a password (in dev: Mailpit).
5. Demo users (`make seed`) are separate: `seed_demo` creates them with the published demo password and does not need this command.

## Demo script (client walkthrough)
Follows the demo story in `REQUIREMENTS.md` §2. Prepare a **fresh** stack before every client demo (a posted ledger
cannot be reset): `docker compose ... down -v`, up, `migrate`, then `python manage.py seed_demo --profile demo`
(about 2–3 minutes; prod-like stacks need `SEED_DEMO_PASSWORD`). It gives about 1,000 items, three months of
movements, transfers, returns, adjustments, three month-end snapshots, and one item already low in WH-A. Wait a
minute after seeding: the statement e-mail is being built. The same path runs as `frontend/e2e/demo-v1.spec.ts`
(`DEMO_STORY=1`).

The walk shows less than `REQUIREMENTS.md` §2 in two places: in step 2 the custom field and in step 3 the roles are
already there from the seed. The demo profile also has one entitlement rule (a requisitioner may draw five blue pens a
month; more needs the store in-charge). Steps 6 and 7 are run after step 9, so the pen totals there stay 100 + 200. To show the seeded ones live, add a custom field (Administration › Custom fields) and a role
(Administration › Roles › New role) by hand.

Items used: A4 Paper 70 gsm `PAP-00001`, Ball Pen Blue `STA-00001`, Laptop `COM-00001`, Copper Cable 1.5 sq mm
`CAB-00001` (no stock yet).

| Step | Sign in as | Click path | Show |
|---|---|---|---|
| 1 | orgadmin | Sign in (username + password; a second factor is not switched on yet, D-029) | Dashboard of Spectrum Demo Ltd.; switch theme (bottom of sidebar) and language |
| 2 | orgadmin | Administration › Setup checklist; Master data › Items (search `কাগজ`); Warehouses › WH-A › Locations | What is set up; Bangla names; location trees |
| 3 | orgadmin | Administration › Roles; Users › abul, hossain, sumi | Store Keeper for Abul (WH-A) and Hossain (WH-B), Supervisor for Sumi (A + B) |
| 4 | orgadmin | Opening stock › Import from Excel. Upload a CSV `warehouse,location,sku,qty,unit_cost,lot_no` with location `NOWHERE`, then again with `A-01-R1-S1`, item `CAB-00001`, 40 at 120 | The check names the bad row and nothing is saved; the fixed file posts once |
| 5 | moinal | Stock in › New, Central Store, scan or type `PAP-00001` twice, Post. Mass stock in › Central Store › Start scanning › Add by hand: `COM-00001`, `A-01-R1-S1`, cost, first serial; scan 19 more; Post. Open the document › Print labels › Download | One line with quantity 2; 20 units with OIDs; a PDF of QR labels |
| 6 *(v1.4)*, run after 9 | rahima, sumi, nazrul | rahima: Requisitions › New requisition, Central Store, 5 × `PAP-00001` and 10 × `STA-00001`, Submit. sumi: open it › Approve. nazrul: open it › Approve | Ten pens are over the five a month allowed, so the store in-charge must approve too; then the stock is reserved |
| 7 *(v1.4)*, run after 9 | abul, rahima | abul: Store queue › add a collection time. rahima: choose it. abul: open the requisition › Issue › Issue these › Send code to requester. rahima: Enter handover code (the code is in her mail and notifications) | Issued against the requisition; received by one-time code; the note prints |
| 8 | abul, hossain, orgadmin | abul: Transfers › New, Central Store → WH-B, `PAP-00001` from `A-01-R1-S1`, 50, Dispatch. hossain: open it › Receive › 45. orgadmin: open it › Settle shortage › Settle | On the road, partly received, 5 written off as lost |
| 9 | sumi | Dashboard; Stock enquiry, search `STA-00001` | WH-A 100 + WH-B 200 = 300; nothing of WH-C |
| 10 | — | Open the mail inbox (Mailpit in dev) | The low-stock alert and the month-end statement with PDF and XLSX |
| 11 | hossain, abul | hossain: Stock in, open a receipt, copy the address. abul: paste it | "Document not found" |
| 12 | anyone | বাং / EN; the four theme buttons; narrow the window or use a phone | Everything switches live |

## Test cases by module
Each phase's final sub-phase ("manual tests and docs") adds a section here. IDs: `TC-<MODULE>-NN`.

### Core / Auth (sub-phases 0.3, 0.4)
| ID | Steps | Expected | Result |
|----|-------|----------|--------|
| TC-AUTH-01 | Open the app, sign in as `orgadmin` with username and password (TOTP once it is enabled) | Dashboard opens; name, role and scope in the header | ☐ |
| TC-AUTH-02 | Sign out, sign in with the email address instead of the username | Works the same | ☐ |
| TC-AUTH-03 | Enter a wrong password 5 times | Keycloak locks the account temporarily | ☐ |
| TC-AUTH-04 | As `abul`, paste the URL of an admin page (e.g. `/admin/roles`) | "Not allowed" page; the API call returns 403 | ☐ |
| TC-AUTH-05 | Switch theme to Dark, reload the page | Dark theme kept | ☐ |
| TC-AUTH-06 | Switch to বাংলা | Menu, titles and buttons in Bangla; Bangla font renders | ☐ |
| TC-AUTH-07 | Open the app at 360 px width (phone) | Sidebar becomes a drawer; no horizontal scroll | ☐ |

### Organization isolation and scope (sub-phases 1.6, 4.4)
| ID | Steps | Expected | Result |
|----|-------|----------|--------|
| TC-SCOPE-01 | As `abul`, open the warehouse list | Only WH-A | PASS (live: `warehouses-phase4.spec.ts` "a store keeper sees only their own warehouse…"; `test_a_warehouse_list_is_the_scope`) |
| TC-SCOPE-02 | As `abul`, open WH-B by its URL | "Warehouse not found" (the API answers 404) | PASS (live: same spec, opens the address orgadmin read; `test_the_list_and_the_detail_are_limited_to_the_warehouses_in_scope`) |
| TC-SCOPE-05 | As `nazrul`, list the warehouses and open WH-B by its URL | WH-A and WH-C (Head Office); WH-B is "Warehouse not found" | PASS (live: `phase4-cases.spec.ts` TC-SCOPE-05/06; `test_an_org_unit_scope_reaches_the_warehouses_of_the_unit_and_its_subtree`) |
| TC-SCOPE-06 | As `sumi`, list the warehouses and open WH-C | WH-A and WH-B only; WH-C is "Warehouse not found" | PASS (live: same spec; `test_a_warehouse_list_is_the_scope`) |
| TC-SCOPE-03 | As `sumi`, stock enquiry for a new "Ball pen, blue" received as 100 in WH-A, 200 in WH-B and 50 in WH-C | WH-A 100 + WH-B 200 = 300; WH-C absent | PASS (live: `e2e/scope-phase6.spec.ts`; `test_reference_scenario_sumi_finds_300_pens_and_nothing_of_wh_c`). The exported stock report: `apps/analytics/tests/test_reports.py` (combined export shows 300, no WH-C, 8.5) |
| TC-SCOPE-04 | As `demo2admin`, search for a Spectrum Demo receipt number, then a location code | Nothing found (item codes exist in both demo organizations, so a code finds only DEMO-2's own item) | PASS (pytest `test_an_item_search_never_crosses_organizations`; live as `demo2admin` in the header search, `e2e/search-phase8.spec.ts`, 2026-12-20) |

### Organizations (sub-phases 1.1, 1.5)
| ID | Steps | Expected | Result |
|----|-------|----------|--------|
| TC-ORG-01 | Sign in as `demo2admin`; look at the header and open Users | Header shows DEMO-2; only DEMO-2 users listed, none of Spectrum's | PASS (`phase1-cases.spec.ts`) |
| TC-ORG-02 | As `demo2admin`, open Organization units | No Spectrum "Head Office" unit | PASS (automated) |
| TC-ORG-03 | As `orgadmin`, open Organization → change the brand colour to a pale yellow | Message "Too light", Save refused; a dark green saves | PASS (vitest `organizations.test.tsx`) |
| TC-ORG-04 | As `orgadmin`, open Organization units, select a unit, add a child, move it under another unit, then under itself | Child appears; move works; move under itself is refused | PASS (vitest + API tests; cycle = 400) |
| TC-ORG-05 | Open the header organization switcher as a user of two organizations | Both listed; choosing one changes the data shown and is remembered after reload | PASS (vitest `orgPrefs.test.tsx`); by hand: `orgadmin` is also a member of DEMO-2 (seeded since the phase 1 close) |
| TC-ORG-06 | As `orgadmin`, create a cost centre and a fiscal year overlapping an existing one | Cost centre created; overlapping year refused (409) | PASS (API tests `test_cost_centre_lifecycle`, `test_fiscal_year_create_list_and_validation`) |
| TC-ORG-07 | Add a second membership for a user and mark it default | Only one default per user; deactivating the default promotes another | PASS (API/service tests) |

### Users (sub-phases 1.2, 1.5)
| ID | Steps | Expected | Result |
|----|-------|----------|--------|
| TC-USR-01 | As `orgadmin`, open Users | 10+ users, `abul` and `nazrul` listed, `demo2admin` not | PASS (automated) |
| TC-USR-02 | Create a user; open Mailpit | E-mail with a set-password link; the user sets a password and signs in | PASS (`users-roles.spec.ts`) |
| TC-USR-03 | Open a user, tab Roles, assign "Store In-Charge"; the user reloads | The user's menu gains "Users" | PASS (`users-roles.spec.ts`) |
| TC-USR-04 | Deactivate a user (type the username to confirm) | User shows Inactive and cannot sign in; history kept; Reactivate works | PASS (vitest `accounts.test.tsx`, API tests) |
| TC-USR-05 | Change theme to Green in Preferences, sign in from another browser | Green theme there too | PASS (automated; found BUG-002) |
| TC-USR-06 | Switch to বাংলা, open Users | Bangla headings and buttons | PASS (automated) |
| TC-USR-07 | Open the app at 360 px on Users, Employees, Roles, Units, Preferences in all four themes | No sideways scroll | PASS (`users-roles.spec.ts`) |
| TC-USR-08 | Open My profile (user menu) | Username, name, e-mail, organizations and permission count shown; no password field | PASS (vitest `accounts.test.tsx`) |
| TC-USR-09 | As `orgadmin`, Employees: create, edit, deactivate an employee | Row appears, changes, shows Inactive; employee number cannot be edited | PASS (vitest + API tests `test_employees_api.py`) |
| TC-USR-11 | As an admin of one organization, change the e-mail of, reset, or deactivate a user who also belongs to another organization; also add such a user as a member | Refused 403 `shared_user`; a super admin may | PASS (`test_identity_guards.py`) |
| TC-USR-10 | Open a user, Reset password (type the username) | "The reset e-mail was sent"; Mailpit has the link; the app never shows a password | PASS (vitest + `users-roles.spec.ts` e-mail flow) |

### Roles and scope (sub-phases 1.3, 1.4, 1.5)
| ID | Steps | Expected | Result |
|----|-------|----------|--------|
| TC-RBAC-01 | As `abul`, look at the menu | No Users or Roles link | PASS (automated) |
| TC-RBAC-02 | As `abul`, open `/admin/roles` and `/admin/users` by URL | "You are not allowed to open this page"; API returns 403 | PASS after BUG-001 |
| TC-RBAC-03 | As `orgadmin`, open Roles, pick Store Keeper | Permissions grouped by module with Sensitive marks; assignments card lists `abul` | PASS (automated) |
| TC-RBAC-04 | As `nazrul` (Head Office scope), open Users | Only users of Head Office and below; no "New user" button | PASS after BUG-003 |
| TC-RBAC-05 | As an editor without a permission, add it to a role | 403 `cannot_grant`, message in the current language | PASS (vitest + API tests) |
| TC-RBAC-06 | Assign yourself a role | Refused (`self_assignment`) | PASS (API tests) |
| TC-RBAC-07 | Assign a role with a valid-until date before the valid-from date, then with a sensible range | End before start refused (400 `range`); a sensible range accepted, and the assignment grants nothing before its start or after its end | PASS (`test_invalid_input`, `test_validity_dates_are_inclusive_and_future_assignments_wait`) |
| TC-RBAC-09 | As a unit-scoped role editor, widen a role's scope, add a permission you hold only in your unit to an organization-wide role, deactivate it, or edit a role you hold yourself | Refused 403 (`cannot_grant` / `self_assignment`) | PASS (`test_role_edit_guards.py`) |
| TC-RBAC-08 | Open a user, tab Roles | Assignments with scope chips and the permission count (effective access) | PASS (vitest `accounts.test.tsx`) |

<!-- Each later phase appends: ### <Module> (sub-phase N.x) with TC-<MOD>-NN rows -->

### Audit and sessions (sub-phases 2.1, 2.4; includes attachments and the logo)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-AUD-01 | As `orgadmin`, change anything (e.g. an employee's designation), then `GET /api/v1/audit-logs/` | The newest entry names you, the action, and only the changed fields with before/after | PASS (`test_service_coverage.py`, `test_api.py`) |
| TC-AUD-02 | Sign in as `abul`, wait 5 minutes (or run the task `audit.sync_login_events`), `GET /api/v1/me/login-events/` | A `LOGIN` row with time and IP; running the task again adds nothing | PASS (dev stack 2026-12-18, `test_login_events.py`) |
| TC-AUD-03 | Sign in as `abul` in one browser; as `orgadmin` `POST /api/v1/users/<abul id>/force-logout/`; reload as `abul` | 204; `abul`'s next request is 401 and they must sign in again; signing in again works | PASS (dev stack 2026-12-18, `test_sessions.py`) |
| TC-AUD-04 | As `orgadmin`, `POST /api/v1/attachments/` with a PDF on the organization, then `GET …/download-url/` and open the URL | The file downloads; the same URL is 404 after 5 minutes | PASS (dev stack 2026-12-18; expiry: `test_the_link_expires_after_five_minutes`) |
| TC-AUD-05 | As `orgadmin`, open Administration › Audit log, filter by record type "User" | Entries newest first with the changed fields as before → after; "Load more" adds older ones | PASS (`audit.test.tsx`, Playwright `admin-phase2.spec.ts`) |
| TC-AUD-06 | Sign in as `abul` in a second browser; as `orgadmin` open Sessions, press Force logout on `abul`'s newest row and type `abul` | Without reloading, `abul` presses the bell and lands on the sign-in form; `orgadmin` stays signed in | PASS (Playwright, two browser contexts) |
| TC-AUD-07 | As `orgadmin`, Organization › Logo › Upload a PNG | The sidebar shows it on every page; Remove brings the "SI" mark back | PASS (Playwright `admin-phase2.spec.ts`, `test_attachments.py::TestOrganizationLogo`) |
| TC-AUD-08 | As `orgadmin` upload a PDF on the organization; as `demo2admin` open that attachment, its download link, an `orgadmin` audit entry, and the audit and session lists | 404 for each; the lists hold nothing of Spectrum Demo | PASS (dev stack 2026-12-18, live calls; `test_api.py` isolation tests) |
| TC-AUD-09 | Try to `UPDATE` or `DELETE` an audit row (SQL, ORM, `bulk_update`) | Refused by the Postgres trigger and by the Python guard | PASS (`test_append_only.py`; the live SQL attempt was not run on the dev database) |
| TC-AUD-10 | As a reader whose scope is one unit, open the audit log, sign-in history and sessions | Only entries and people of that unit; another unit's object is 404 | PASS (`test_a_unit_scoped_reader_sees_only_their_units`, `test_login_events_follow_the_unit_scope`, `test_outside_the_unit_scope_is_404`) |
| TC-AUD-11 | As `orgadmin` upload `run.exe` renamed to `.pdf`, then an 11 MB PDF | 400 `type_not_allowed`, then 400 `too_large`; nothing stored | PASS (dev stack 2026-12-18, live calls) |
| TC-AUD-12 | Change something with a password-like field (SMTP password, a secret setting); read the audit log | The value is masked (`***`) at any depth; the text of the secret appears nowhere | PASS (`test_record.py` masking tests, `test_the_audit_log_never_holds_the_password`; live: the 50 newest entries hold no secret text) |
| TC-AUD-13 | As `orgadmin`, open Administration › Sign-in history; filter by "Failed attempt" | Newest first, each row with time, user, event, IP, device and place; the filter is sent to the server; an empty list says so | PASS (`audit.test.tsx` "names the event and the device") |
| TC-AUD-14 | As any user open the user menu › My sessions and › My sign-ins | Only my own rows (no user column on sign-ins); "End session" asks me to type my user name; an empty list says so | PASS (`audit.test.tsx` `MySessionsPage`, `MyLoginsPage`) |
| TC-AUD-15 | As `orgadmin`, open the Organization page, an organization unit and a user (History tab) | A History panel with the entries of that record only, and an Attachments panel on the first two; without `audit.log.view` / `files.attachment.view` the panels are absent | PASS for the components (`audit.test.tsx` `AuditTrail`, `AttachmentList`); their placement on the three pages is checked by hand only (no page-level test) |

### Master Settings (sub-phases 2.2, 2.4; includes modules, terminology, numbering)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-SET-01 | As `orgadmin`, `PUT /api/v1/settings/org.date_format/` with `{"value": "YYYY-MM-DD"}`, then with `{"value": null}` | First the value with source `ORGANIZATION`, then the default with source `DEFAULT`; DEMO-2 is unaffected | PASS (`TestSettings`) |
| TC-SET-02 | As `orgadmin`, `PUT /api/v1/feature-flags/rfid/` with `{"enabled": true}` | On for this organization only; a module that is off answers 404 on its endpoints | PASS (`TestFeatureFlags`, `test_modules.py`) |
| TC-SET-03 | As `orgadmin`, `POST /api/v1/terminology/` with `{"key": "menu:warehouses", "text_en": "Stores"}` | 201; every member gets it from `GET /api/v1/terminology/`; the screens use it from 2.4 | PASS (`TestTerminology`) |
| TC-SET-04 | 20 documents take a number at the same moment, 5 more fail after taking one | Numbers 1 to 20, no gap and no duplicate | PASS (`test_gap_free_under_20_concurrent_allocations`) |
| TC-SET-05 | As `orgadmin`, Master Settings › Date format › YYYY-MM-DD › Save; open Audit log; then Reset to inherited | The row says "Set at Organization", every date on screen reads `2026-12-18 10:30`; after the reset it says "Product default" and dates read `18/12/2026 10:30` | PASS (Playwright) |
| TC-SET-06 | As `orgadmin`, Terminology › Change a label: `menu:item.warehouses` → "Stores" | The sidebar says "Stores" at once (and after a reload); removing the override brings "Warehouses" back | PASS (`settings.test.tsx` `applyTerminology`) |
| TC-SET-07 | As `orgadmin`, Numbering › New series: type `requisition`, prefix `REQ` › Save; edit the prefix | The series is listed with pattern `{PREFIX}-{YYYY}-{SEQ:6}` and next number 1; the counter itself cannot be edited | PASS (`settings.test.tsx` "creates a series", `test_api.py` number series) |
| TC-SET-08 | In Master Settings open a secret setting | The field is a password input, empty, saying only that a value is saved; the API never returns it | PASS (`settings.test.tsx` "a secret is write-only", `test_secrets.py`) |
| TC-SET-09 | As `orgadmin` set a value at level SYSTEM; set `files.max_upload_mb` to 500 | 403; 400 (the limit is 25); the Master Settings level switch is shown to a super admin only | PASS (dev stack 2026-12-18, live calls; `test_system_level_is_for_a_super_admin`) |
| TC-SET-10 | As a member with no permission, `GET /api/v1/display-settings/` and `/feature-flags/`; try `GET /settings/` | The first two answer, the last is 403 | PASS (`test_display_settings.py`, role matrix) |
| TC-SET-11 | As `orgadmin`, open Master Settings › Modules and switch a module on, then Reset | The switch changes at once; the source says "Set at Organization" and goes back to the default after Reset; a member without the manage permission sees the switches disabled | PASS (`settings.test.tsx` "turns a module off for the organization") |

### Notifications (sub-phases 2.3, 2.4; includes e-mail settings)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-NTF-01 | As `orgadmin`, `POST /api/v1/users/<abul id>/reset-password/`; open Mailpit; as `abul`, `GET /api/v1/notifications/` | Within seconds: the e-mail in Mailpit, an in-app notification for `abul`, a `SENT` row in `GET /api/v1/notification-deliveries/` | PASS (dev stack 2026-12-18, `test_fan_out.py`) |
| TC-NTF-02 | As `orgadmin`, `POST /api/v1/email-config/test/` with `ADMIN_NOTIFICATION_EMAIL` set | `{"sent": true}` and the message in Mailpit with that address as BCC | PASS (`test_the_test_email_reaches_mailpit_with_the_admin_bcc`) |
| TC-NTF-03 | Stop Mailpit, trigger TC-NTF-01 again | The delivery is retried and ends as `FAILED` with a short reason | PASS (`test_a_failed_delivery_is_retried_then_logged_as_failed`) |
| TC-NTF-04 | As `orgadmin`, Master Settings › E-mail › type an address › Send test email | "The test e-mail was sent." and the message is in Mailpit (http://localhost:18025) for that address | PASS (Playwright) |
| TC-NTF-05 | As `orgadmin`, Notification rules › Wording › pick "Role given" › Preview | The text shows each variable as `[name]`; nothing is saved until Save | PASS (`notifications.test.tsx`, `test_api.py::TestTemplatePreview`) |
| TC-NTF-06 | As `abul`, with an unread notification, press the bell | The count shows, the drawer lists it in bold, opening it marks it read and the count drops | PASS (`notifications.test.tsx`) |
| TC-NTF-07 | Trigger the same event twice inside a rule's throttle window | One message; the second is logged as `SKIPPED` | PASS (`test_throttling_skips_a_second_message_inside_the_window`) |
| TC-NTF-08 | Make a rule for a private event (password reset) naming other people | Only the person the event is about is notified | PASS (`test_a_private_event_reaches_only_its_person_whatever_the_rule_says`) |
| TC-NTF-09 | As `orgadmin`, E-mail settings › enter a password › Save; reload the page and the API | The field is empty and the answer says `has_password`; changing the host asks for the password again; without `FIELD_ENCRYPTION_KEY` on the server the save is 503 with a clear message | PASS (`TestEmailConfig` tests, `notifications.test.tsx`; live on the dev stack the 503 was seen because the dev `.env` has no key) |
| TC-NTF-10 | As `demo2admin`, open a notification rule, template or delivery of Spectrum Demo | 404 | PASS (`test_other_organization_is_404` for each) |
| TC-NTF-11 | As `abul`, open the user's notification list (bell › View all notifications) and press Mark all read | Newest first, unread in bold; the count in the bell drops to 0; an empty list says so | PASS (`notifications.test.tsx` `NotificationsPage`) |
| TC-NTF-12 | As `orgadmin`, Notification rules › New rule: pick an event, tick E-mail and "The person it is about", Save; then edit its name and switch it off | The rule is listed with its channels and recipients; a private event offers only "the person it is about" | PASS (`notifications.test.tsx` "creates a rule…", "edits a rule", "lists rules and turns one off") |
| TC-NTF-13 | As `orgadmin`, Notification rules › E-mail log | Each delivery with time, event, address, status and a short reason when it failed; filter by status | PASS (`notifications.test.tsx` "the e-mail log tab…") |
| TC-UI-01 (every phase 2 screen) | Open every phase 2 screen at 360 px in Classic, Light, Dark, Green, in English and Bangla | No sideways scrolling, headings readable | PASS (Playwright, 13 screens × 4 themes + Bangla) |

### Master data (sub-phases 3.1–3.4)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-MD-01 | As `orgadmin`, open Setup checklist (`/admin/setup`) | Each step shows Done or To do from the real data (units, categories, item types, items, roles, e-mail); opening stock says "Later phase"; since 4.3 the warehouse and location steps count real rows (a person without `warehouses.warehouse.view` sees "No access") | PASS (`masterdata.test.tsx` "marks each step done or to do", `masterdata-phase3.spec.ts` phone-width case, which since 4.4 expects Done for warehouses and locations) |
| TC-MD-02 | Units: New unit with code `U123456`, then add the same code again, then Deactivate it | First saved and listed; the second shows "already used" in the dialog; the row becomes Inactive (nothing is deleted) | PASS (live: `phase3-cases.spec.ts` TC-MD-02; `test_api.py` duplicate code 409) |
| TC-MD-03 | Units › Conversions: BOX → PCS factor 12; try KG → PCS; try the reverse of an existing rule | 12 works; KG → PCS is 400 `cross_class`; the reverse is 409 `duplicate_conversion`; `convert(1, BOX, PCS)` is exactly 12 and back | PASS (`test_services.py` `test_the_result_rounds_half_up_at_six_places`, `test_across_classes_without_an_item_rule_is_400`, `test_a_rule_for_one_item_wins_and_is_the_only_way_across_classes`) |
| TC-MD-04 | Categories: drag Paper under Electrical, then try to drop Stationery under its own child, and use Move on a phone | The subtree and the paths move; the cycle is refused (400 `cycle`); the Move dialog does the same | PASS (`masterdata.test.tsx` "moves a category from the dialog", `test_services.py` `test_a_category_moved_under_its_own_descendant_is_400`) |
| TC-MD-05 | Create an item without an SKU in a category with prefix `PAP`; create another; type an SKU that is taken | `PAP-00001`, `PAP-00002`; the taken SKU is 409 `duplicate_code`; the SKU never changes on edit; 20 simultaneous creations get 20 different numbers | PASS (`test_items.py` `test_the_sku_comes_from_the_category_prefix_and_counts_up`, `test_twenty_concurrent_creations_get_twenty_different_consecutive_skus`, `test_the_sku_never_changes`) |
| TC-MD-06 | Items: search the Bangla word `কাগজ`, an SKU fragment in lower case, and an old code `PL-0003` | Each finds the right items; the search never shows another organization's items | PASS (live: `phase3-cases.spec.ts` TC-MD-06; `test_search.py`, `test_an_item_search_never_crosses_organizations`) |
| TC-MD-07 | Item form: add a custom field (e.g. a required text), create an item without it, then with it; open the item's Custom fields tab | Without it the form shows the error under that field; with it the item is saved and the tab shows the value; deactivating the field hides it | PASS (live: `masterdata-phase3.spec.ts` first case; `masterdata.test.tsx`, `test_custom_fields.py`) |
| TC-MD-08 | Suppliers: New supplier with a Bangla name; search by the Bangla name; set a rating of 6 | Saved and found; rating 6 is 400; no bank account fields exist | PASS (live: `phase3-cases.spec.ts` TC-MD-08; `test_suppliers_api.py`) |
| TC-MD-09 | Receivers: list; filter by type Employee; rename an employee, then look at their party | Linked parties show the linked record's current name; a linked party takes no names of its own (400 `linked_party`) | PASS (`test_parties.py`, `test_suppliers_api.py` parties cases) |
| TC-MD-10 | On an item that has stock movements, try to change the tracking mode or base unit | The fields are disabled with the reason; the API answers 422 `locked_after_movements`; the database trigger refuses a direct change | PASS (`masterdata.test.tsx` "locks tracking mode and base unit", `test_items.py` `test_after_movements_changing_tracking_is_422_and_nothing_changes`) |
| TC-MD-11 | Deactivate a category that an item uses, then create a new item in it; open the old item | The new item is 400 `inactive`; the old item keeps working and can be edited | PASS (`test_items.py` `test_a_deactivated_category_is_rejected_for_a_new_item`, `test_an_existing_item_keeps_working_after_its_category_was_deactivated`) |
| TC-MD-12 | As `demo2admin`, open an item, supplier, party, unit or custom field of Spectrum Demo by id | 404 for every one; lists never show them | PASS (`tests/isolation/test_masterdata_isolation.py`, ten kinds) |
| TC-MD-13 | As a member with only `masterdata.item.view`, open the item list and try New item, Edit and Units | The list opens; New item and Edit are not shown; the API answers 403 to writes; a unit-scoped member gets 403 `scope_too_narrow` | PASS (`test_items_api.py` `test_create_and_edit_are_separate_permissions`, `test_a_narrow_role_cannot_write`; `masterdata.test.tsx` "has no New item button") |
| TC-MD-14 | Open every master data screen at 360 px in Classic, Light, Dark, Green and in Bangla | No sideways scrolling; headings readable; loading, empty and error states exist | PASS (live: `imports-phase3.spec.ts` 360 px case, 12 screens × 5; plus a Chrome look at Items in Green and the import screen in Dark with Bangla) |
| TC-MD-15 | Run `make seed` twice | The second run adds nothing; both organizations have 13 units, the category tree, about 215 items with Bangla names, 15 suppliers and the parties | PASS (`test_seed.py` `test_the_second_run_adds_nothing_and_both_organizations_are_seeded`) |
| TC-MD-16 | Item types, Brands, Manufacturers: create one of each, change its name, Deactivate, then Reactivate; try the same code twice | Each is saved and listed; the code is never sent when changing; the row becomes Inactive and back; the second code is 409 `duplicate_code` | PASS (`masterdata.test.tsx` "creates a brand and never sends the code when changing one"; `apps/masterdata/tests/test_api.py::TestEveryMaster`, which runs for every master kind) |
| TC-MD-17 | On an item: open the Attachments and Audit tabs; upload a small PDF; try a member with only `masterdata.item.view` and another organization's admin | The file is listed and the change shows in Audit; the second user is refused; the other organization gets 404 | PASS (`apps/masterdata/tests/test_attachments.py`: `test_an_item_or_supplier_takes_an_attachment_and_lists_it`, `test_another_organization_gets_404`, `test_the_records_own_view_permission_is_needed`, `test_a_unit_scoped_member_cannot_reach_master_data_attachments`; the Audit tab is the shared `AuditTrail` component) |
| TC-MD-18 | Open a form that uses the item, supplier or receiver picker; type part of a name in English or Bangla | The list narrows as you type and the chosen record shows by name (a receiver also shows its type) | PASS (`masterdata.test.tsx` "ItemPicker", "SupplierPicker and PartyPicker") |

### Warehouses (sub-phases 4.1–4.4, cases 17–19 added by the phase 4 audit)
Sign in as `orgadmin` unless a row says otherwise. Every live case is in `frontend/e2e/phase4-cases.spec.ts` or `warehouses-phase4.spec.ts`; the E2E-… warehouses they make are deactivated at the end (a warehouse is never deleted).
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-WH-01 | Warehouses › New warehouse: code `E2E-1`, a name, Save | The warehouse page opens on Locations with the four system places (Receiving, Quarantine, Dispatch, In transit); the list shows the warehouse | PASS (live: `phase4-cases.spec.ts` TC-WH-01/02/06; `test_creates_the_four_system_locations`) |
| TC-WH-02 | New warehouse again with the same code | "already used" in the dialog (API 409 `duplicate_code`); a code is unique inside the organization and never changes | PASS (live: same case; `test_duplicate_code_is_a_conflict_per_organization`, `test_the_code_is_not_changed_by_a_patch`) |
| TC-WH-03 | On a warehouse: Add location `Z1` and `Z2`, select Z1, then Add inside selected `R1` | The tree shows Z1 with R1 under it, the new child in view; full codes `Z1`, `Z1-R1`; a place deeper than the level names allow is refused (400) | PASS (live: TC-WH-03/05; `test_a_tree_builds_full_codes_and_paths`, `test_the_levels_limit_the_depth`). Found by this case and fixed: a parent that got its first child stayed folded |
| TC-WH-04 | Add many: prefix Z, 1 to 50, 2 digits; Check, then Create; then once more with a code that exists | Check says 50 would be created and writes nothing; Create makes 50 and the list says 50; with an existing code the call is refused whole (409) unless "skip existing" is ticked | PASS (live: `warehouses-phase4.spec.ts` first case; `test_fifty_locations_in_one_call`, `test_preview_writes_nothing`, `test_all_or_nothing_when_a_code_exists`, `test_skip_existing_builds_below_what_is_there`) |
| TC-WH-05 | Drag a place onto another; use Move on a phone; try to move a place inside its own child; try to move a system place | The subtree and the full codes follow; the Move choice leaves out the place and its children; the API refuses a cycle (400), a clash (409), a tree too deep and any move of a system place | PASS (live: TC-WH-03/05 for Move and its choice; drag walked by hand in Chrome in 4.3; `test_a_cycle_is_400_and_a_clash_is_409`, `test_two_opposite_moves_never_make_a_loop`, `test_a_system_location_cannot_be_deactivated_or_moved`) |
| TC-WH-06 | Deactivate a warehouse, look at the list, Reactivate; try to deactivate a place that has active children, and a system place | The row is kept (Inactive, then Active); the place with children and the system place are refused; nothing is deleted | PASS (live: TC-WH-01/02/06; `test_deactivate_and_reactivate`, `test_a_location_with_active_children_cannot_be_deactivated`). The "no stock on hand" refusal comes with 5.1 |
| TC-WH-07 | Location level names: choose a new warehouse, rename level 1 to `Building`, Save; open the warehouse | "Level names saved."; the tree shows Building › Aisle › Rack…; a place at the top says Level: Building; a level that places already use cannot be dropped | PASS (live: TC-WH-07; `test_in_use_levels_are_flagged_and_cannot_be_dropped`, `test_a_warehouse_can_have_its_own_levels`) |
| TC-WH-08 | Open WH-A › Team (and switch on "Include organization-wide roles") | abul, moinal, sumi, nazrul and guard, each with the role and scope they hold; not hossain (WH-B); the Team tab is read-only and links to Users | PASS (live: `warehouses-phase4.spec.ts` Team case; `test_the_team_is_grouped_by_role_and_follows_the_scopes`, `test_whole_organization_holders_are_listed_only_when_asked`) |
| TC-WH-09 | WH-A › Item policies: change the minimum of a row, Save, put it back; give a minimum above the maximum; under Item type rules choose a type and press Do not allow here, switch the rule, Remove it | The row shows the new value; a minimum above the maximum is 400 and nothing is saved; the rule is listed, switches and goes away | PASS (live: TC-WH-09 changes and restores a row; `test_a_bad_policy_is_refused_and_nothing_is_saved`, `test_the_database_refuses_negative_levels_and_a_maximum_below_the_minimum`, `test_type_rules_one_per_type_and_warehouse_and_changeable`). The type-rule section is a vitest case (`warehouses.test.tsx` "lists the type rules, blocks a type…"); the posting call that refuses a blocked item comes with 5.2 |
| TC-WH-10 | Users › a person › Assign role with the scope Warehouses and two warehouses; then open that person's Warehouses list | The dialog needs at least one warehouse; the chips show the codes; the person sees those warehouses and no others from the next call; revoking removes them | PASS (vitest `warehouses.test.tsx` "offers the Warehouses scope and sends the chosen warehouses", "shows one chip per warehouse code"; pytest `test_a_warehouses_assignment_needs_a_list_and_no_other_mode_takes_one`, `test_revoking_takes_effect_on_the_next_call`). The dialog was opened by hand in Chrome in 4.3 without saving; the whole flow was not run live |
| TC-WH-11 | As `abul` (view, no create/edit), open the warehouse list and WH-A | No New warehouse, no Edit / Deactivate, policies read-only; the API answers 403 to a write | PASS (live: `warehouses-phase4.spec.ts` store keeper case for New; vitest "hides policy editing without the permission"; `test_a_viewer_cannot_write`, `test_no_permission_is_403`) |
| TC-WH-12 | As `demo2admin`, open a Spectrum Demo warehouse, location, policy, rule, team by id | 404 for each; never listed | PASS (pytest `tests/isolation/test_warehouses_isolation.py`, nine cases) |
| TC-WH-13 | Custom fields › New field for Warehouses; then New warehouse | The form asks for the field; the warehouse page shows the label and value; History shows the creation; a required field that is missing is 400 `custom_fields.<code>`; a `cf.<code>` column appears in the warehouse import file and a required one makes a row without it an error | PASS (live: TC-WH-13; `test_custom_fields.py` six cases; `test_warehouse_custom_fields_are_columns_and_a_required_one_is_asked_for`) |
| TC-WH-14 | Open the warehouse list and every tab of WH-A at 360 px in Classic, Light, Dark, Green and in Bangla | No sideways scrolling; the Bangla tab names show; loading, empty and error states exist | PASS (live: TC-WH-14 checks every tab in four themes and Green in Bangla; the states are vitest cases in `warehouses.test.tsx`) |
| TC-WH-15 | Run `make seed` twice | WH-A, WH-B, WH-C with their trees, six policies for the central store and the assignment lists exist once | PASS (`test_the_three_warehouses_their_units_and_trees`, `test_seeding_twice_changes_nothing`) |
| TC-WH-16 | Posting rules: a location in maintenance, blocked or inactive; capacity SOFT and HARD | Receipts into maintenance are refused unless the setting allows; blocked and inactive take nothing; HARD refuses a post over the capacity, SOFT only warns | PASS (pytest `test_inactive_and_blocked_take_nothing`, `test_maintenance_lets_stock_leave_but_not_arrive`, `test_hard_refuses`, `test_soft_is_the_default_and_only_warns`). The rules are checked by `can_post_to`; the posting service calls them from 5.2, so no screen can show them yet |
| TC-WH-17 | Excel import / export › Warehouses and Locations: download each template, add a warehouse and, in another file, locations by warehouse + full code (child listed before its parent, a parent that does not exist, a system place); export both and upload the export back | New warehouses get their four system places; the child before its parent is still made (top down); the missing parent is a row error; system places are neither imported nor exported; the round trip says "No change" for every row; a person without the warehouse permissions organization-wide is refused | PASS (pytest `test_warehouse_import.py`: `test_a_warehouse_file_creates_warehouses_with_their_system_locations`, `test_locations_are_made_from_the_top_down_whatever_the_order_of_the_file`, `test_a_location_whose_parent_does_not_exist_is_a_row_error`, `test_system_locations_are_neither_imported_nor_exported`, `test_the_export_is_a_valid_import_that_changes_nothing`, `test_importing_needs_the_warehouse_permissions_organization_wide`). Not run live through the screen |
| TC-WH-18 | Select a place on WH-A › Edit: rename it, switch Pickable off, give a weight capacity, set the status to Maintenance, Save; then try to change its code | The detail panel shows the new name, flags, capacity and a Maintenance chip; the code field is locked (a PATCH never sends it and the API ignores it); a negative capacity is 400; a quantity capacity without its unit is 400 | PASS (vitest `warehouses.test.tsx` "sends the changed name, flag and weight capacity, and never the code"; pytest `TestLocations::test_create_read_change_deactivate_reactivate`, `test_capacity_round_trip`, `test_a_quantity_needs_its_unit`, `test_negative_capacity_is_refused`). Not run live |
| TC-WH-19 | Roles › open a role whose default scope is Warehouses | The page lists the role's default warehouses by code (read-only; changing the list waits for 13.2); a role of another scope shows none | PASS (vitest `rbac.test.tsx` "shows the warehouses a WAREHOUSES role reaches by default, by code"; pytest `test_a_role_default_list_is_the_scope_of_an_inherit_assignment`). Not run live |
| TC-WH-20 | WH-A › select a place that has a capacity (set one with Edit: quantity 40 M) | The panel shows "used / capacity" with a meter, amber from 80 %; weight and volume say the use is not known; the Stock tab lists item, place, lot, status, on hand, reserved, available | PASS (walked live in 6.4; `documents.test.tsx` "CapacityMeter"; `test_usage_counts_the_stock_in_a_location_against_its_capacity`) |

### Ledger and stock enquiry (sub-phases 5.1–5.7)
Live cases are in `frontend/e2e/phase5-cases.spec.ts` and `stock-phase5.spec.ts`; both post their own stock, so run them only against a dev or test database. Cases about locks, triggers, concurrency and valuation cannot be driven from a screen before 6.x and are proven by the named tests.
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-LED-01 | A receipt is posted (no document screens until 6.x: the spec posts through the posting service). As `orgadmin`, Stock enquiry, search the item | One row per warehouse, location and status with on hand, reserved, available and value; the totals row covers all rows | PASS (live: `phase5-cases.spec.ts`; `test_stock_is_listed_and_filtered`) |
| TC-LED-02 | The same item as `sumi`, `abul`, `hossain` | `sumi` sees WH-A and WH-B (227), `abul` only WH-A (27), `hossain` only WH-B (200); totals never count a hidden warehouse | PASS (live: `phase5-cases.spec.ts`; `test_enquiry_rows_and_totals_leave_out_what_is_out_of_scope`, `test_history_shows_only_the_warehouses_in_scope`) |
| TC-LED-03 | The same item as `mgmt` and as `sumi` (who lacks `view_value`) | `orgadmin` and `mgmt` see ৳2,270.00; the others see a dash and no amount | PASS (live: `phase5-cases.spec.ts`; `test_abul_and_sumi_see_no_values_and_management_does`) |
| TC-LED-04 | Filter Status = Damaged; Save filter; reload; choose the saved filter; delete it | Only the damaged row (10); the saved filter brings back search and status | PASS (live: `phase5-cases.spec.ts`; `test_stock_is_filtered_by_status_code`, `test_the_units_of_one_place_are_one_row_and_empty_rows_are_hidden`) |
| TC-LED-05 | Ledger tab, item and type Issue in the address; also filter by date and warehouse | Only matching movements, newest first, loaded in pages by cursor | PASS (live: `phase5-cases.spec.ts`; `test_the_ledger_uses_cursor_pagination`, `test_movements_and_transactions_are_filtered`) |
| TC-LED-06 | Item › Ledger tab, choose WH-A (bin card) | In, out and running balance per transaction; the closing balance (27) equals the stock | PASS (live: `phase5-cases.spec.ts`; `test_the_bin_card_running_balance_equals_the_balance_table`, `test_the_bin_card_carries_the_balance_across_pages_and_dates`) |
| TC-LED-07 | Open a receipt, Reverse: give a reason and type the number | The button stays disabled until both are given; a REV transaction is linked both ways and the stock is back | PASS (live: `phase5-cases.spec.ts`; `test_reversal_is_the_exact_opposite_and_links_both_ways`, `test_a_reversal_is_done_once_and_is_not_itself_reversed`, `test_reversal_needs_a_key_and_replays`) |
| TC-LED-08 | Reverse the receipt of 100 when only 27 are left in WH-A | Refused with a message; nothing is written and the totals are unchanged | PASS (live: `phase5-cases.spec.ts`; `test_a_reversal_that_would_go_below_zero_writes_nothing`) |
| TC-LED-09 | Open the same transaction as `abul` and as `nazrul` | Only `nazrul` (holds `inventory.transaction.reverse`) is offered Reverse; the API refuses the rest | PASS (live: `phase5-cases.spec.ts`; `test_without_the_permission_it_is_403`) |
| TC-LED-10 | Receive 3 of a serialized item; Stock enquiry › Units; open one | Three OIDs, each quantity 1, with an official location and an internal barcode | PASS (live: `phase5-cases.spec.ts`; `test_a_serialized_receipt_of_three_creates_three_oids_of_one_each`, `test_a_serialized_line_is_one_unit_and_only_receipts_create_them`, `test_the_oid_prefix_is_a_setting`) |
| TC-LED-11 | Edit an item that has movements | Tracking mode and base unit are disabled | PASS (live: `phase5-cases.spec.ts`; `test_the_item_is_locked_after_its_first_posting`) |
| TC-LED-12 | Try to deactivate WH-A while it holds stock | Refused: "still holds stock" (409 `has_stock`); the same for a location | PASS (live: `phase5-cases.spec.ts`; `test_a_warehouse_with_stock_cannot_be_deactivated`, `test_a_location_with_stock_cannot_be_deactivated`) |
| TC-LED-13 | Run `make ledger-verify` after the cases | "Ledger verified…", exit 0; a tampered balance makes it exit 1 | PASS (live: `phase5-cases.spec.ts`; `test_ledger_verify_passes_then_fails_on_a_tampered_balance`, `test_ledger_verify_checks_values`) |
| TC-LED-14 | Lots tab, filter by expiry from / to | Only lots expiring inside the range, both ends included | PASS (live: `stock-phase5.spec.ts`; `test_lots_are_filtered_by_expiry_date`, `test_lot_numbers_are_unique_per_item_and_dates_in_order`) |
| TC-LED-15 | Stock screens in Bangla, the four themes and at 360 px | Bangla digits with lakh grouping; no sideways scroll of the page | PASS (live: `stock-phase5.spec.ts` "Bangla digits, the four themes and a 360 px screen") |
| TC-LED-16 | Issue more than is available, or two lines that together exceed it | 422 `insufficient_stock`, nothing written, no number used; only AVAILABLE stock is issued and reserved stock is not | PASS (automated: `test_insufficient_stock_is_422_and_nothing_is_written`, `test_two_lines_of_one_balance_are_added_up`, `test_reserved_stock_cannot_be_issued`, `test_only_available_stock_is_issued`, `test_available_leaves_out_reserved_and_what_may_not_be_issued`, `test_numbers_are_taken_in_sequence_and_a_failure_leaves_no_gap`) |
| TC-LED-17 | Allow negative stock for one warehouse, then issue below zero; try it with a serialized item | Only that warehouse goes below zero; a serialized item never does; negative stock has no value | PASS (automated: `test_negative_stock_only_when_the_warehouse_allows_it`, `test_one_warehouse_can_be_allowed_to_go_negative_alone`, `test_a_serialized_item_never_goes_negative`, `test_negative_stock_has_no_value_and_the_covering_receipt_loses_it`) |
| TC-LED-18 | Post at the same time: two issues, two reversals, one key twice, opposite moves | Exactly one wins where only one can; no deadlock; no balance or layer used twice | PASS (automated: `tests/concurrency/`: `test_two_issues_that_together_exceed_the_stock_exactly_one_wins`, `test_two_reversals_of_one_transaction_exactly_one_wins`, `test_one_key_sent_twice_at_once_posts_once`, `test_opposite_moves_do_not_deadlock`, `test_two_fifo_issues_never_take_the_same_layer_twice`, `test_a_place_cannot_be_deactivated_while_stock_is_arriving`) |
| TC-LED-19 | Send the same request again with the same Idempotency-Key, then another request with it | The first answer is replayed and nothing is written; a different request is 409 | PASS (automated: `test_the_same_key_replays_without_writing`, `test_the_same_key_with_another_request_is_409`, `test_a_refused_request_does_not_use_up_its_key`, `test_a_key_is_required`) |
| TC-LED-20 | Try to UPDATE or DELETE a movement or a posted transaction in SQL | The database refuses; only POSTED → REVERSED with its link is allowed; TRUNCATE is withheld by `harden_privileges` | PASS (automated: `test_raw_update_of_a_movement_fails`, `test_raw_delete_of_a_movement_fails`, `test_no_other_column_of_a_posted_transaction_changes`, `test_posted_to_reversed_with_the_link_succeeds`, `test_lines_of_a_posted_transaction_are_frozen`, `test_the_role_cannot_truncate_the_ledger_and_audit_tables`) |
| TC-LED-21 | Break a balance rule in SQL: reserved above on hand, reserved or on hand below zero, two balances for one place | CHECK and unique constraints refuse | PASS (automated: `test_reserved_cannot_exceed_on_hand`, `test_reserved_cannot_be_negative`, `test_on_hand_cannot_be_negative`, `test_one_balance_per_place_even_without_lot_and_unit`, `test_quantities_keep_six_decimals_and_never_become_floats`) |
| TC-LED-22 | Look for a second way to write stock | Only the posting service writes movements and balances (import contract and a source check) | PASS (automated: `test_nothing_but_the_posting_service_writes_the_ledger`, `test_only_the_posting_path_moves_a_unit`; `lint-imports`) |
| TC-LED-23 | Look at the statuses and reasons of a new organization | Eight system statuses with their flags, seven reasons; adding twice changes nothing; own statuses may be added | PASS (automated: `test_the_eight_system_statuses_exist_with_their_flags`, `test_seeding_twice_changes_nothing_and_keeps_edits`, `test_an_organization_may_add_a_status_of_its_own`, `test_a_new_organization_gets_its_defaults_through_the_event`) |
| TC-LED-24 | Post in another unit; to a blocked place; an item the warehouse may not hold; over capacity | Converted to the base unit; refused with its code; capacity SOFT warns, HARD refuses | PASS (automated: `test_quantities_are_converted_to_the_base_unit`, `test_a_blocked_place_refuses`, `test_an_item_the_warehouse_may_not_hold_or_a_deactivated_one_is_refused`, `test_capacity_soft_warns_and_hard_refuses`) |
| TC-LED-25 | Value the CONCEPT §42 example under each method; issue across three FIFO layers; reverse | Weighted average ৳1,650, FIFO ৳1,600, specific ৳1,200; value never negative; a used FIFO receipt cannot be reversed | PASS (automated: `test_concept_42_two_lots_of_one_item`, `test_concept_42_specific_identification_keeps_each_lots_cost`, `test_fifo_issue_across_three_layers`, `test_fifo_refuses_to_reverse_a_receipt_that_was_used`, `test_a_weighted_average_reversal_never_leaves_value_without_stock`) |
| TC-LED-26 | Change the valuation method or average scope after the first posting | 422 `locked_after_posting` (database too) | PASS (automated: `test_the_method_and_scope_change_until_the_first_posting_only`, `test_the_database_also_refuses_a_change_of_method`) |
| TC-LED-27 | Move or issue a unit that holds others; detach; nest in a circle | What is inside goes with it; a detached unit moves alone; cycles refused | PASS (automated: `test_issuing_a_parent_issues_everything_inside_it`, `test_moving_a_parent_moves_its_children_and_reversal_brings_them_back`, `test_a_unit_inside_another_moves_only_with_it_until_detached`, `test_cycles_and_second_parents_are_refused`) |
| TC-LED-28 | Register an identifier twice; deactivate and register again; post with a hardware detection on a unit | Unique while active; posting never touches the detected location | PASS (automated: `test_an_active_identifier_is_unique_and_free_again_after_deactivation`, `test_every_location_has_an_internal_barcode`, `test_posting_never_writes_what_hardware_detected`) |
| TC-LED-29 | Ask for another organization's stock, units or transactions | 404; without the permission 403; bad filters 400 | PASS (automated: `test_another_organizations_stock_is_not_found`, `test_another_organizations_things_are_404`, `test_they_are_isolated_by_organization`, `test_bad_input_is_400`, `test_unknown_rows_are_404`) |
| TC-LED-30 | Check what a posting leaves behind | Audit entry and `inventory.posted` / `.reversed` event after commit | PASS (automated: `test_events_are_published_after_commit`, `test_the_event_context_names_the_transaction_and_its_warehouse`, `test_the_inventory_event_types_are_registered_in_both_languages`) |
| TC-LED-31 | Many random postings and reversals in a row | The balances always equal the sum of the movements | PASS (automated: `test_the_ledger_and_the_balances_always_agree`) |
| TC-LED-32 | Register another barcode as primary on a unit or a location | Refused; the internal barcode stays primary; without the flag it is added | PASS (automated: `test_the_internal_barcode_stays_primary`) |

### Opening stock (sub-phase 6.1)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-OPN-01 | As `orgadmin` open Opening stock, enter a WH-A line and post | A numbered `OPN-` transaction; the setup checklist step is Done | PASS (`e2e/opening-phase6.spec.ts`) |
| TC-OPN-02 | Post the same item in the same warehouse again | Refused on the line, in the chosen language | PASS (same spec) |
| TC-OPN-03 | Enter an item kept in lots with a lot number and expiry date | The lot is made and shows on the transaction | PASS (same spec) |
| TC-OPN-04 | Import a file with a row that lacks a cost, then the fixed file | The check names the cell and nothing is written; the fixed file posts | PASS (same spec; one posting: `test_a_bad_row_shows_in_the_dry_run_and_the_fixed_file_posts_once`) |
| TC-OPN-05 | Open the screen in Bangla, the four themes, at 360 px; sign in as a keeper | No sideways scrolling; the keeper has no entry and cannot post | PASS (same spec) |
| TC-OPN-06 | Reverse an opening, then post the item again; reverse one whose stock has left | Allowed; the second is refused and nothing changes | PASS (automated: `test_a_reversed_opening_no_longer_counts`, `test_reversing_an_opening_whose_stock_has_left_writes_nothing`) |
| TC-OPN-07 | Switch `inventory.allow_additional_opening` on and post the item again | Accepted | PASS (`test_the_setting_allows_another_opening`) |

### Stock documents (sub-phases 6.2–6.4)
"Live" is a Playwright run on the dev stack; `doc` is `e2e/documents-phase6.spec.ts`. The named tests are in `apps/inventory/tests/`.

| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-DOC-01 | Stock in: write a draft, look at the stock, Post | A draft moves nothing; posting gives a `RCV-` number and adds the stock; a line without a place goes to the item's default or Receiving | PASS (live: `doc`; `test_a_draft_moves_and_reserves_nothing_and_posting_receives_it`, `test_a_line_without_a_location_goes_to_the_default_or_receiving_place`) |
| TC-DOC-02 | Stock out to a receiver; try without a receiver; try more than is there | `ISS-` number; a receiver is required; too much is refused on the line, nothing is written, the draft stays | PASS (live: `doc`; `test_an_issue_needs_a_receiver`, `test_insufficient_stock_writes_nothing_and_leaves_the_draft`, `test_a_receiver_deactivated_later_stops_posting_not_editing`) |
| TC-DOC-03 | Post into a blocked place, a disallowed item, over a HARD and a SOFT capacity | Blocked and disallowed are refused; HARD refuses, SOFT warns | PASS (`test_a_blocked_location_is_rejected`, `test_a_disallowed_item_is_rejected`, `test_capacity_refuses_when_hard_and_warns_when_soft`) |
| TC-DOC-04 | Change a draft in two tabs; change a posted or cancelled document; press Post twice | 412 for the stale tab; posted and cancelled are read-only; one posting | PASS (`test_a_stale_version_is_412_and_changes_nothing`, `test_a_posted_or_cancelled_document_is_not_changed`, `test_create_edit_post_and_replay_through_the_api`) |
| TC-DOC-05 | Receive a lot and serialized items, then issue them | The lot and the OIDs are captured and can be chosen on the issue | PASS (`test_lots_and_units_are_captured_and_issued`) |
| TC-DOC-06 | Reverse a posted document from its page | The stock is put back; the document shows the reversal | PASS (live: `doc`; `test_reversing_the_transaction_puts_the_stock_back`) |
| TC-DOC-07 | Return, then Inspect part of it to Available and part to Damaged | Returned stock cannot be issued before inspection; no more than waits is inspected; a reversed inspection waits again | PASS (live: `doc`; `test_returned_stock_is_not_available_until_inspected`, `test_no_more_is_inspected_than_waits_and_a_reversed_inspection_waits_again`, `test_a_quarantined_return_goes_to_the_quarantine_place`) |
| TC-DOC-08 | Adjustment up and down; without a reason; with a reason of the wrong direction; with approval switched on | A reason is required and must fit; with approval another person posts | PASS (live: `doc`; `test_an_adjustment_adds_and_removes_and_needs_a_reason`, `test_a_reason_of_the_wrong_direction_and_missing_stock_are_refused`, `test_with_approval_on_another_person_posts`) |
| TC-DOC-09 | Status change Available to Damaged | The quantity moves between statuses, the total is unchanged; both statuses must differ and a reason is given | PASS (`test_a_status_change_moves_quantity_between_statuses_only`, `test_a_status_change_needs_two_different_statuses_and_a_reason`) |
| TC-DOC-10 | Pool move (CR-101) | With a second pool, moving part of a balance to it leaves the total unchanged and shows two balances | PASS (`test_a_pool_move_is_written_posted_and_filtered`) |
| TC-DOC-10 | The screens in Bangla, four themes, 360 px; as a keeper | No sideways scrolling; the keeper has no adjustment screen; 403 / 404 from the API | PASS (live: `doc`; `test_without_the_permission_it_is_403`, `test_outside_the_scope_or_organization_is_404`) |
| TC-DOC-11 | On a document page: attach a file, open History, press Print | The file is listed; the changes are listed; the print view leaves out the buttons | NOT RUN by hand. Partly automated: `test_the_warehouse_scope_decides_who_attaches_files`, `test_every_change_of_a_document_is_audited`; nothing tests the print view |

### Transfers (sub-phases 6.5, 6.6)
`trf` is `e2e/transfers-phase6.spec.ts`; the named tests are in `test_transfers.py`.

| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-TRF-01 | `abul` sends 10 from WH-A to WH-B (not their warehouse); double-click Dispatch | One `TRF-`; the goods are on the road and listed in In transit | PASS (live: `trf`; `test_the_whole_road_over_the_api_and_a_replay_posts_once`) |
| TC-TRF-02 | `hossain` receives 6 of 10 | Partly received; 4 stay on the road | PASS (live: `trf`; `test_dispatch_receive_and_write_off_leave_the_right_balances`) |
| TC-TRF-03 | Settle the shortage: write off; in another transfer, return it | Written off leaves the books; returned goes back to the place it left | PASS (live write-off: `trf`; `test_a_shortage_can_go_back_and_a_full_delivery_is_received`) |
| TC-TRF-04 | Send or receive more than is there | Refused, nothing written | PASS (`test_sending_or_receiving_too_much_writes_nothing`, `test_two_dispatches_at_once_one_wins`) |
| TC-TRF-05 | With approval on: Approve, then Cancel; approve another and Dispatch | Approving reserves, cancelling releases, dispatching consumes | PASS (`test_approval_reserves_cancel_releases_and_dispatch_consumes`). The setting was not switched on in a live run |
| TC-TRF-06 | Reverse the transactions of a transfer | Taken back in order; a partly received dispatch is not reversed | PASS (`test_reversals_take_the_transfer_back_in_order`, `test_a_partly_received_dispatch_is_not_reversed_even_with_other_stock_in_transit`) |
| TC-TRF-07 | Act from the wrong end; without the permission; from another organization | Only the source dispatches and the destination receives; 403 / 404 | PASS (live: `trf`; `test_each_end_does_only_its_own_part`, `test_no_permission_is_403_and_other_scope_or_organization_is_404`) |
| TC-TRF-08 | Reserve by hand, let it expire, release another; reserve the same stock twice at once | Reserved never exceeds on hand | PASS (`test_reservations_by_hand_expire_and_release`, `test_two_reservations_at_once_never_hold_more_than_is_there`, `test_reservations_over_the_api`). There is no reservation screen |
| TC-TRF-09 | The screens in Bangla, four themes, 360 px | No sideways scrolling | PASS (live: `trf`) |

### Approvals (sub-phases 9.1, 9.2)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-APR-01 | As `orgadmin`, design a two-step chain for adjustments; ask for approval of a draft; approve; sign in as `nazrul` and approve; post | Step 2 waits for step 1; the card names who answered and who is next; the post succeeds after both | PASS (`approvals-phase9.spec.ts`) |
| TC-APR-02 | Return or reject without a reason, then with one; try to approve your own document | A reason is required; a return keeps the draft, a rejection cancels it; your own is refused | PASS (`test_return_leaves_a_draft_with_the_comment_and_reject_cancels`, `test_nobody_approves_their_own_unless_the_organization_allows_it`, `workflow.test.tsx`) |
| TC-APR-03 | The inbox and chain designer in Bangla and at 360 px | No sideways scrolling; texts in Bangla | PASS (`approvals-phase9.spec.ts`) |
| TC-APR-04 | A chain of "2 of 3"; chains with conditions and priority; a document no chain matches | Completes on the second person; the highest matching chain; refused unless auto-approve is set | PASS (`test_min_two_of_three_completes_on_the_second_person_and_one_person_counts_once`, `test_conditions_and_priority_choose_the_chain`, `test_without_a_matching_chain_it_is_refused_unless_told_to_approve`) |
| TC-APR-05 | Delegate with the setting off, then on; leave an approval waiting past the reminder hours | Refused, then allowed to one who may approve; a reminder is sent. No delegate button on screen yet (API) | PASS (`test_delegation_needs_the_setting_and_a_person_who_may_approve`, `test_reminders_after_the_hours_set`) |
| TC-APR-06 | Change a draft that is waiting or approved | Approval is needed again | PASS (`test_a_changed_draft_takes_its_approval_back`, `test_a_change_to_an_approved_draft_needs_approval_again`) |
| TC-APR-07 | An approver of another warehouse, and another organization, open an approval | "Not found" | PASS (`test_outside_the_warehouse_is_not_found_and_outside_the_list_is_refused`, `test_chains_and_approvals_of_another_organization_are_not_found`) |
| TC-APR-08 | Two approvers click Approve at once | One decision is made | PASS (`tests/concurrency/test_approval_concurrency.py`) |
| TC-APR-09 | With delegation on, an approver hands an approval to someone else | Only people who may approve it are offered; it now waits for that person | PASS (`test_who_may_take_an_approval_over_is_listed_to_its_approvers_only`, `test_delegation_needs_the_setting_and_a_person_who_may_approve`) |

### Requisitions (sub-phases 9.3 to 9.5)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-REQ-01 | Approve a requisition, then issue part and the rest | Stock held on approval, consumed by each issue, never above approved | PASS (`test_approval_holds_issue_consumes_and_never_more_than_approved`) |
| TC-REQ-02 | Send the handover code, enter a wrong one, then the right one | Wrong is refused and audited; only the requester gets the code | PASS (`test_the_handover_code_reaches_only_the_requester`) |
| TC-REQ-03 | Leave an approved requisition uncollected past the expiry days | Expired, hold released, requester told | PASS (`test_expiry_releases_the_rest`) |
| TC-REQ-04 | Rahima asks, Sumi lowers and approves, Abul adds a time, Rahima picks it, Abul scans and issues, sends the code, Rahima enters it | Each step shows the new state; the note downloads | PASS (`requisitions-phase9.spec.ts`) |
| TC-REQ-05 | The requisition screens in the four themes and in Bangla at 360 px | No sideways scrolling; texts in Bangla | PASS (`requisitions-phase9.spec.ts`) |
| TC-REQ-06 | Ask for more than an entitlement rule allows, with each mode | Warn says so; block refuses submit; extra approval adds a step | PASS (`test_a_block_rule_stops_the_submit_and_counts_what_was_issued`, `test_warn_only_says_and_extra_approval_adds_a_step`, demo step 6) |
| TC-REQ-07 | Approve a requisition with too little free stock | Waits for stock, or approves partly, as the setting says; nothing is over-held | PASS (`test_shortage_waits_or_approves_partly`, `test_not_enough_stock_writes_nothing`) |
| TC-REQ-08 | Fill a collection time beyond its capacity | Refused | PASS (`test_collection_times`) |
| TC-REQ-09 | Return, reject and cancel a waiting requisition | Return gives the draft back; reject ends it; cancel releases what was held | PASS (`test_return_goes_back_to_draft_and_reject_ends_it`, `test_cancel_releases`) |
| TC-REQ-10 | Demo story steps 6 and 7 on the demo profile | As the demo script says | PASS (`demo-v1.spec.ts`) |
| TC-REQ-11 | Reverse the issue of a requisition | The goods are owed and held again | PASS (`test_reversing_an_issue_owes_and_holds_the_goods_again`) |
| TC-REQ-12 | Run the three requisition reports | Outstanding, issued against asked, entitlement use, for the reader's stores only | PASS (`test_the_reports`) |
| TC-REQ-13 | The store queue at 360 px | No sideways scrolling | PASS (`requisitions-phase9.spec.ts`) |
| TC-REQ-14 | Draw part of an entitlement last month and part now | Only this period's part counts | PASS (`test_entitlement_counts_only_what_left_the_store_in_the_period`) |
| TC-REQ-15 | Confirm receipt with a signed note attached | Recorded as confirmed by attachment | PASS (`test_receipt_confirmed_with_a_signed_note`) |
| TC-REQ-16 | Administration › Entitlement limits: add, change, switch off; four themes, Bangla at 360 px | Saved as shown; no sideways scroll | PASS (`settings-screens.spec.ts`) |

### Custody (sub-phase 9.6)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-CUS-01 | Issue a returnable item to `rahima`; she opens My custody | The item with quantity and due date | PASS (`custody-phase9.spec.ts`) |
| TC-CUS-02 | `nazrul` hands part of it to another employee in the custody register | Two records, one per holder | PASS (`custody-phase9.spec.ts`) |
| TC-CUS-03 | `nazrul` asks to write off the rest; `orgadmin` approves in Approvals | Written off; ledger shows an adjustment with reason LOST | PASS (`custody-phase9.spec.ts`, `test_a_write_off_waits_for_approval_and_posts_the_loss`) |
| TC-CUS-04 | `orgadmin` opens Employees, Custody on the employee | "Not clear" with what is still held | PASS (`custody-phase9.spec.ts`) |
| TC-CUS-05 | Return the item (Returns screen) | The record closes | PASS (`test_issuing_opens_custody_and_returning_closes_it_in_parts`) |
| TC-CUS-06 | Let the due date pass | Holder and store in-charge notified, weekly | PASS (`test_overdue_tells_holder_and_store_once_a_week`) |
| TC-CUS-07 | Reverse the issue after part was returned; then reverse the return first | Refused; then the record opens again and the issue reverses | PASS (`test_reversals_undo_the_register`) |
| TC-CUS-08 | A keeper of another warehouse, and another organization, open the register | Nothing listed; "not found" | PASS (`test_who_may_and_who_may_not`) |
| TC-CUS-09 | Run the reports Items in custody and Overdue custody | What each holder has, with days over | PASS (`test_the_reports`) |
| TC-CUS-10 | The register and My custody in the four themes and in Bangla at 360 px | No sideways scrolling; texts in Bangla | PASS (`custody-phase9.spec.ts`) |
| TC-CUS-11 | Hand a serialized unit to another employee; write off a container with a unit inside | The unit shows the new custodian; both custody records close | PASS (`test_a_unit_opens_custody_and_handing_over_moves_the_custodian`, `test_writing_off_a_container_closes_what_was_inside`) |

### Reorder and expiry (sub-phase 6.7)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-ROR-01 | Receive below the reorder point of WH-A; open Low stock as `nazrul` | One open warning and an e-mail in Mailpit | PASS (live: `e2e/reorder-phase6.spec.ts`) |
| TC-ROR-02 | Keep issuing, then receive above the point | Still one warning; it resolves by itself; a later fall raises a new one | PASS (`test_raised_once_however_often_it_is_posted_and_resolved_by_a_receipt`) |
| TC-ROR-03 | Reserve below the point, then release | Raised, then resolved | PASS (`test_reserving_counts_as_taking_and_releasing_gives_back`) |
| TC-ROR-04 | Who is mailed; who sees and acknowledges | Only the Store In-Charge of that warehouse (admin BCC); 403 / 404 for others; acknowledge once | PASS (live acknowledge: same spec; `test_low_stock_mail_reaches_only_the_in_charge_of_that_warehouse`, `test_the_list_and_acknowledge`) |
| TC-ROR-05 | A lot that expires within `inventory.expiry_alert_days` | The daily digest names it, not the later one | PASS (`test_the_daily_digest_names_the_lots_about_to_expire`). The 07:00 schedule was not waited for |
| TC-ROR-06 | Low stock in Bangla, four themes, 360 px | No sideways scrolling | PASS (live: `e2e/reorder-phase6.spec.ts`) |

### Imports (sub-phase 3.5)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-IMP-01 | As `orgadmin`, Excel import / export › Units › download the template; open it | Sheets Data, Help and Lists; the header is `English / বাংলা`, a grey example row starting with `#`, drop-downs for the fixed lists | PASS (`test_imports.py` `test_a_template_has_the_columns_an_example_and_lists`, `test_api.py` downloads) |
| TC-IMP-02 | Upload a CSV with one new unit; read the preview; press Import now | The preview says "The check is done and nothing was saved" and shows one New row; after Import now: "The import is finished" and the job is in the history; the unit exists | PASS (live: `imports-phase3.spec.ts` first case; `test_upload_check_commit_with_the_background_tasks`) |
| TC-IMP-03 | Upload the same file again | A warning "This exact file was already imported", the row says No change, Import now is disabled | PASS (live: `imports-phase3.spec.ts` first case; `test_the_same_file_again_warns_that_it_was_imported`) |
| TC-IMP-04 | Export the current Items and upload that file back | 0 new, 0 changed, 0 errors; nothing to import (a round trip changes nothing) for all nine kinds | PASS (live: `phase3-cases.spec.ts` TC-IMP-04; `test_export_then_import_changes_nothing_for_every_kind`) |
| TC-IMP-05 | Upload a file with a wrong row (empty name, class `NOT_A_CLASS`) in each mode | The row shows the cell and a message in English or Bangla; Import now is disabled in "Import nothing"; "Import the good rows" imports the others; the error file has the Errors and Data sheets | PASS (live: `imports-phase3.spec.ts` second case; `test_per_row_imports_the_good_rows_and_reports_the_bad`, `test_the_error_file_lists_every_problem_in_both_languages_and_the_failed_rows`) |
| TC-IMP-06 | Switch to Bangla and open the import screen | Heading, steps, buttons, statuses and the history are in Bangla | PASS (live: `phase3-cases.spec.ts` TC-IMP-06; Chrome look in Dark) |
| TC-IMP-07 | Categories file with a child before its parent, and a path that would move a category | The child is created after its parent; the move is refused (`moved`) | PASS (`test_imports.py` `test_a_parent_category_made_earlier_in_the_file_is_found`, `test_categories_by_path`) |
| TC-IMP-08 | Items file with custom field columns `cf.<code>`, a wrong choice, and a cleared cell | The right value is saved; the wrong one is an error on that column; a cleared cell clears the value | PASS (`test_custom_field_columns_for_items_and_suppliers`) |
| TC-IMP-09 | As a member with `imports.job.run` only, then with item permissions only, then both; and as a unit-scoped member | 403 for the first two; 201 for both together (items only; suppliers still 403); 403 `scope_too_narrow` for the unit-scoped member | PASS (`test_api.py` `TestPermissions`) |
| TC-IMP-10 | As `demo2admin`, open an import job of Spectrum Demo (detail, rows, error file, commit, discard) | 404 for each; never listed | PASS (`test_another_organizations_job_is_404_and_never_listed`, `test_imports_isolation.py`) |
| TC-IMP-11 | Import 1,000 items; for the record 10,000 | 1,000 items check and import within the test's budget (100 ms an item; 30-44 ms measured); 10,000 took 594 s and 563 s (about 58 ms an item): the prompt's "under 2 minutes" is not met, see D-048 (10) | PASS for 1,000 (`test_volume.py`); known gap for 10,000 (measured 2026-12-18) |

### Labels (7.1)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-LBL-01 | Items: tick an item, Print labels, PDF then ZPL | A file downloads; Print history lists both | PASS (live: `e2e/labels-phase7.spec.ts`) |
| TC-LBL-02 | Scan the printed Code 128 and QR | Same value as the label shows | PASS by software decoding (`test_the_codes_on_the_printed_page_scan`); not tried with a scanner or on paper |
| TC-LBL-03 | Labels: edit a template as `orgadmin` | The preview shows the label | PASS (live) |
| TC-LBL-04 | Bangla item name on a PDF label | Bangla shaped correctly | PASS (`test_bangla_text_can_be_taken_from_the_pdf`; page image checked by eye) |
| TC-LBL-05 | Item page, Barcodes: add a supplier barcode twice, on two items | The second is refused | PASS (`test_a_supplier_barcode_that_is_taken_is_refused`) |
| TC-LBL-06 | Labels page in Bangla, four themes, 360 px | No sideways scrolling | PASS (live) |

### Scanning (7.2)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-SCN-01 | New stock in, choose the warehouse, scan an item twice | One line, quantity 2 | PASS (live: `e2e/scanning-phase7.spec.ts`, simulated scanner) |
| TC-SCN-02 | Scan an unknown code | "Nothing here has the code" | PASS (live) |
| TC-SCN-03 | Scan a unit or location of a warehouse outside your scope | Not found | PASS (`test_out_of_scope_is_not_found`) |
| TC-SCN-04 | Camera button | The camera opens; Done closes it | PASS with Chromium's fake camera; reading a real label with a phone is NOT TESTED |
| TC-SCN-05 | A real USB or Bluetooth scanner | As TC-SCN-01 | NOT RUN (no device) |
| TC-SCN-06 | Phone over HTTPS: open a stock in, tap Camera, allow it, point at a printed Code 128 and a QR label; try the light button | Each code is read once and becomes a line; the light toggles where the phone has one | NOT RUN (needs device) |
| TC-SCN-07 | USB scanner in keyboard mode on a computer: click the scan box, tick "Keep ready", scan five labels in a row | Five scans, marked as scanned, none lost; the box stays ready | NOT RUN (needs device) |
| TC-SCN-08 | Scanner that sends a prefix or suffix: set `identification.scan_prefix` / `scan_suffix` in Master Settings, scan | The extra characters are removed and the item is found | PASS (`test_scan.py`) |
| TC-SCN-09 | Phase 7 screens in the four themes, English and Bangla, at 1280 and 360 px | No page errors, no sideways scroll, theme applied | PASS (scripted walk 2026-12-19, 80 page views) |
| TC-SCN-10 | On a transfer, scan an item into a line, save the draft and open it again | The line keeps how it was entered and the scanned code | PASS (`test_a_transfer_line_remembers_how_it_was_entered`) |
| TC-SCN-11 | Print labels for a unit outside your warehouses, or more than 1000 labels | Not found; refused | PASS (`test_labels.py`) |

### Identification policies (7.3)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-POL-01 | Administration → Identification: make an item Required; enter it by hand on a stock in and post | Refused: scan the items | PASS (live: `e2e/policies-phase7.spec.ts`) |
| TC-POL-02 | Scan the item on that line and post | Posted | PASS (live) |
| TC-POL-03 | Precedence: item over item type over warehouse over organization | Most specific wins | PASS (`test_the_most_specific_level_wins`) |
| TC-POL-04 | Policy screen in Bangla at 360 px | No sideways scroll | PASS (live) |
| TC-POL-05 | Barcode and QR both required: scan only one label | Refused; both labels on the line post | PASS (`test_two_required_technologies_need_both`) |
| TC-POL-06 | Every policy Disabled: run the document screens | Everything posts as before | PASS (full `make e2e` with both Disabled, 2026-12-19) |
| TC-POL-07 | Dispatch a transfer of a required item without a scan | Refused | PASS (the check is the posting service's: `test_policies.py`; transfer dispatch gives it the line's scans) |
| TC-POL-08 | Required: mass stock in and out by scanning serial numbers | Posts; a required QR code is not proven by a serial | PASS (`test_a_scanned_serial_proves_its_unit_in_and_out`) |

### Mass stock in and out (7.4)
| ID | Steps (phone width) | Expected | Result |
|---|---|---|---|
| TC-MAS-01 | Mass stock in: item and location on the first row, scan serials, Post | One receipt, one unit per row | PASS (live: `e2e/mass-phase7.spec.ts`) |
| TC-MAS-02 | Mass stock out: scan units and an unknown code, reload, Post | Counters right, session kept, unknown left out after confirming | PASS (live) |
| TC-MAS-03 | Scan an issued unit again | "Already issued on ISS-…", not posted | PASS (live) |
| TC-MAS-04 | 500 units in one issue | Under 3 s | PASS (`test_500_units_are_issued_in_under_three_seconds`) |
| TC-MAS-05 | Install the app on a phone over HTTPS | It installs; scan screens open | NOT RUN (needs a phone and a trusted certificate) |
| TC-MAS-06 | Open another person's session by its address | Not found | PASS (`test_a_session_is_its_owners_and_scoped`) |
| TC-MAS-07 | Leave a session past `identification.scan_session_hours` | It takes no more scans, leaves the list, can be discarded | PASS (`test_an_expired_session_*`) |
| TC-MAS-08 | Send the same "add rows" request twice | Added once | PASS (`test_every_change_needs_a_key_and_a_retry_adds_nothing`) |
| TC-MAS-09 | Scan a reserved unit | Listed as not issuable: reserved | PASS (`test_a_reserved_unit_is_not_shown_as_valid`) |

### Dashboards (sub-phases 8.1, 8.2)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-DASH-01 | As `sumi`, open the dashboard | Numbers of WH-A + WH-B only, no money, no management tab | PASS (`e2e/dashboard-phase8.spec.ts`; `test_sumis_kpis_are_wh_a_and_wh_b_without_wh_c`) |
| TC-DASH-02 | As `mgmt`, open the management dashboard | Stock value, trend, ABC and category charts | PASS (`test_every_widget_answers_with_real_stock`, `e2e/dashboard-phase8.spec.ts`; refused without the permission: `test_management_widgets_need_the_management_permission`) |
| TC-DASH-03 | Filter by a warehouse outside the scope (API) | 404 | PASS (`test_a_warehouse_out_of_scope_or_of_another_organization_is_not_found`) |
| TC-DASH-04 | A sum including a warehouse whose values the person may not see | No value shown | PASS (`test_values_are_hidden_when_one_warehouse_of_the_sum_is_not_priced`) |
| TC-DASH-05 | Reverse a receipt, look at receipts today and the trend | It counts nowhere | PASS (`test_a_reversed_receipt_counts_nowhere`) |
| TC-DASH-06 | Edit the layout: move, resize, hide, save; reload; back to default | Kept per person; default returns | PASS (`e2e/dashboard-phase8.spec.ts`; `test_a_saved_layout_is_mine_and_can_be_reset`, `test_a_resized_and_moved_card_is_kept`) |
| TC-DASH-07 | Save filters with a warehouse, then lose that warehouse | The saved filter drops it | PASS (`test_a_saved_warehouse_that_was_taken_away_is_dropped`) |
| TC-DASH-08 | As `guard` (no dashboard permission) | Told there is no dashboard | PASS (`e2e/dashboard-phase8.spec.ts`) |
| TC-DASH-09 | As `mgmt`: four themes, Bangla, 360 px | Readable, no sideways scroll | PASS (`e2e/dashboard-phase8.spec.ts`) |

### Reports (sub-phases 8.3–8.5)
| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-RPT-01 | As `sumi`, run Stock balance, untick columns, export CSV, XLSX, PDF | Screen and all files hold only the chosen columns | PASS (`e2e/reports-phase8.spec.ts`; `test_a_column_that_was_not_chosen_is_in_none_of_the_four_formats`) |
| TC-RPT-02 | Run separate, then combined | A section and total per warehouse; then one row per item, over warehouses in scope only | PASS (`test_separate_has_a_section_and_a_total_per_warehouse`, `test_combined_adds_up_only_the_warehouses_in_scope`) |
| TC-RPT-03 | Ask for a warehouse outside the scope | 404; it never appears in a file | PASS (`test_a_warehouse_out_of_scope_never_appears`) |
| TC-RPT-04 | Without `view_value` | No money column offered or given | PASS (`test_without_the_value_permission_money_is_neither_offered_nor_given`) |
| TC-RPT-05 | A role without Excel, or without the export permission, or without the report | Refused | PASS (`test_a_role_without_excel_is_refused_excel`, `test_without_the_export_permission_no_file_whatever_the_role_says`, `test_a_role_without_the_report_sees_nothing_and_is_refused`) |
| TC-RPT-06 | Export in Bangla (PDF, XLSX) | Bangla readable | PASS (`test_bangla_is_readable_in_the_pdf_and_the_workbook`) |
| TC-RPT-07 | Export a name starting with `=` | Stays text, no formula | PASS (`test_a_name_that_looks_like_a_formula_stays_text`) |
| TC-RPT-08 | Export more than 5,000 rows or 20 PDF pages | Made in the background, announced, downloaded | PASS (`test_a_large_report_is_made_in_the_background_and_announced`, `test_a_pdf_of_many_pages_is_queued`) |
| TC-RPT-09 | Lose the warehouse while a report is queued | Refused | PASS (`test_a_queued_report_is_refused_when_the_warehouse_was_taken_away`) |
| TC-RPT-10 | Save a report with its choice; open History | Comes back; every export listed and audited | PASS (`e2e/reports-phase8.spec.ts`; `test_every_export_is_recorded_and_audited`) |
| TC-RPT-11 | Open every report of the standard pack | Each opens and answers | PASS (`e2e/reports-phase8.spec.ts`; `test_the_pack_is_complete`) |
| TC-RPT-12 | Item ledger; movement, receipts, issues registers; transfers | Running balance; reversed documents left out of the registers (the movement register shows the movement and its reversal); in-transit shown | PASS (`test_item_ledger_carries_a_running_balance`, `test_receipts_issues_and_opening_registers`, `test_a_reversed_receipt_is_left_out_of_the_registers_and_cancels_in_the_ledger`, `test_transfers_show_what_is_on_the_road`) |
| TC-RPT-13 | Low stock, near expiry, held, slow-moving, ageing | Match the stock | PASS (`test_low_stock_near_expiry_and_held`, `test_slow_moving_and_ageing`) |
| TC-RPT-14 | User activity and audit trail without an organization-wide `audit.log.view` | Not available | PASS (`test_audit_reports_need_the_audit_permission_for_the_whole_organization`, `test_an_audit_permission_for_one_warehouse_is_not_enough`) |
| TC-RPT-15 | Export button on stock, ledger, stock in/out, transfers, low stock | The report behind the page, with its filters | PASS (`e2e/reports-phase8.spec.ts`; filters: `reports.test.tsx` "exports with the filters of the page") |
| TC-RPT-16 | Four themes, Bangla, 360 px | Readable, no sideways scroll | PASS (`e2e/reports-phase8.spec.ts`) |
| TC-RPT-17 | Issues register: choose a receiver type, type a department, type a purpose | Only the matching issues | PASS (`test_the_receiver_filters_find_what_matches`, `reports.test.tsx` "offers a choice and free text filters") |
| TC-RPT-18 | On a report, "Who may use it": tick an export for a role; on the dashboard, save a layout as a role's default | Seeing is ticked with it; the default is saved | PASS (`settings-screens.spec.ts`, `AccessDialog` test) |

### Release and deployment (sub-phase 8.7)

| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-REL-01 | Start the stack with the production overlay (`docs/DEPLOY.md`) and open it | Only Nginx is published; pages load with the security headers and no CSP violation | PASS (demo walk on the prod-like stack, 2026-12-20) |
| TC-REL-02 | Run `deploy/scripts/backup.sh`, then `restore.sh` into a fresh stack | Database and attachments return; `ledger_verify` agrees | PASS (by hand, 2026-12-19) |
| TC-REL-03 | Run `deploy/scripts/smoke.sh` | Every check says ok | PASS (by hand, 2026-12-19) |

### Snapshots and search (sub-phase 8.6)
To try by hand: `manage.py backfill_snapshots --from <YYYY-MM> --org SPECTRUM-DEMO` (any finished month).

| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-SNP-01 | Take two following months | Closing of one is the opening of the next, and matches the ledger | PASS (`test_closing_of_a_month_is_the_opening_of_the_next`, `test_the_figures_are_the_ledgers`) |
| TC-SNP-02 | Take a month twice, or an unfinished one | Refused | PASS (`test_a_snapshot_is_taken_once_and_only_of_a_finished_month`) |
| TC-SNP-03 | Change or delete a snapshot row in the database | Refused by the database | PASS (`test_the_database_refuses_to_change_a_snapshot`) |
| TC-SNP-04 | Nightly run before, on and after the set day | Last month taken once, from the set day | PASS (`test_the_nightly_run_takes_last_month_once_from_the_set_day`, `test_nothing_is_taken_before_the_set_day`) |
| TC-SNP-05 | Take the snapshot with e-mail | PDF and XLSX, each recipient only their warehouses; nobody without stock access | PASS (`test_every_recipient_gets_only_their_own_warehouses`, `test_someone_who_sees_no_stock_is_not_written_to`; arrival seen in Mailpit (demo step 10)) |
| TC-SNP-06 | As `mgmt`, Reports › Monthly snapshots: lines and PDF | Listed, lines shown, file downloads | PASS (`e2e/search-phase8.spec.ts`; `test_the_api_lists_shows_and_downloads_within_the_scope`) |
| TC-SNP-07 | Without `view_value` | No money | PASS (`test_without_the_value_permission_there_is_no_money`) |

| ID | Steps | Expected | Result |
|---|---|---|---|
| TC-SRCH-01 | Type part of an item code; arrow down, Enter | The item opens | PASS (`e2e/search-phase8.spec.ts`) |
| TC-SRCH-02 | Search units, lots, documents, locations as a WH-A keeper | Only those of the warehouses in reach | PASS (`test_items_documents_and_locations_are_found_within_the_scope`, `test_lots_and_units_only_of_the_warehouses_in_reach`, `test_a_unit_is_found_by_its_serial_only_within_reach`) |
| TC-SRCH-03 | A common word | Five of a kind at most | PASS (`test_five_of_a_kind_at_most`) |
| TC-SRCH-04 | One letter; a kind without its permission; another organization | Refused or nothing | PASS (`test_the_term_is_checked_and_another_organization_sees_nothing`, `test_each_kind_needs_its_permission`) |
| TC-SRCH-05 | On a phone, in Bangla, four themes | The box opens under the header, results readable | PASS (`e2e/search-phase8.spec.ts`) |

## Test run log
| Date | Version/tag | Tester | Passed / Failed | Notes / bugs raised |
|------|-------------|--------|-----------------|---------------------|
| 2026-12-20 | 8.8 (master) | Claude (Playwright on the dev and the prod-like stack, pytest, vitest) | TC-DASH-01..09, TC-RPT-01..16, TC-SNP-01..07, TC-SRCH-01..05, TC-SCOPE-04 pass; demo script 9/9 on a freshly seeded prod-like stack; steps 6–7 as a plain stock out, TOTP not asked (D-029) | Claude in Chrome was not connected: screens checked by Playwright and its screenshots, no hand walk |
| 2026-12-19 | 7.5 (master) | Claude (Playwright on the dev stack, pytest, vitest) | All TC-LBL, TC-SCN, TC-POL, TC-MAS cases pass except TC-SCN-05, 06, 07 and TC-MAS-05 (NOT RUN, need devices) | Fixed on the way, inside 7.4: a 500-unit issue took 4.9 s; two older browser tests assumed a unique menu name and a first-page row. Claude in Chrome was not connected. |
| 2026-12-19 | 6.8 (master) | Claude (Playwright on the dev stack, pytest, vitest) | 25 passed / 0 failed (TC-DOC-01..10, TC-TRF-01..09, TC-ROR-01..05, TC-SCOPE-03) | Fixed BUG-007 and BUG-008 with tests. Claude in Chrome was not connected, so no hand walk; screens were checked by Playwright and its screenshots. |
| 2026-12-19 | 5.7 (master) | Claude (Playwright on a copy of the dev database, pytest, vitest) | 31 passed / 0 failed (TC-LED-01..31; 01–15 live, 16–31 by the automated tests) | No product defect found by these cases. BUG-007 (search box on Custom fields, phase 3) stays open. |
| 2026-12-18 | 4.4 (master) | Claude (live Playwright on the dev stack, Chrome, pytest, vitest) | 21 passed / 0 failed (TC-WH-01..16, TC-SCOPE-01, 02, 04, 05, 06) | Found by running the cases and fixed: a parent that got its first child stayed folded in the location tree, so a new place could not be seen (`phase4-cases.spec.ts` TC-WH-03/05); the setup checklist spec still expected "Later phase" for warehouses. Not run live: TC-WH-10 (whole flow), TC-WH-11 apart from the New button, TC-WH-12, 15, 16, TC-SCOPE-04 (automated tests only, cited). Not run at all: TC-SCOPE-03 (needs stock, 6.7). |
| 2026-12-18 | 3.6 (master) | Claude (live Playwright on the dev stack, Chrome, pytest, vitest) | 26 passed / 0 failed (TC-MD-01..15, TC-IMP-01..11; TC-IMP-11 passes for 1,000 items, 10,000 is a known gap) | Bugs found while building 3.5 and fixed with tests: the preview showed "Waiting" rows because rows were read before the check finished (`imports.test.tsx` regression test), radio buttons laid out wrongly by a shared CSS rule; TC-USR-01 (phase 1) made robust against e2e users filling the first page. Not run live: TC-MD-03, 05, 09..13 (automated tests only, cited). |
| 2026-12-18 | 2.5 (master) | Claude (live calls on the dev stack, Playwright, pytest, vitest) | 33 passed / 0 failed after fixes (TC-AUD-01..12, TC-SET-01..10, TC-NTF-01..10, TC-UI-01) | BUG-004 (stale Logo field and a clashing translation key on the Organization page; fixed with a test). Not run live: TC-AUD-09 on the dev database (automated test only), TC-NTF-09 saving a password (the dev `.env` has no `FIELD_ENCRYPTION_KEY`; set it, see DEPLOY.md). |
| 2026-12-18 | Phase 2 audit | Claude (pytest, vitest) | 40 passed / 0 failed (adds TC-AUD-13..15, TC-SET-11, TC-NTF-11..13) | Gaps found by the audit: screens without a functional case, audit rows of terminology/number series not asserted; fixed with tests |
| 2026-12-18 | 1.6 (master) | Claude (automated + vitest) | 18 passed / 0 failed after fixes | BUG-001 no "not allowed" page, BUG-002 new browser ignored server preferences, BUG-003 seeder left demo profiles without a unit (all fixed with tests). TC-AUTH-01..07 and TC-SCOPE-* belong to other phases. |
| 2026-12-20 | 9.7 (master) | Claude (Playwright, pytest, vitest) | All TC-APR, TC-REQ and TC-CUS cases PASS; demo story 10/10 on a fresh demo profile | No BUG rows. Claude in Chrome was not used; screens were checked by Playwright and its screenshots. |
