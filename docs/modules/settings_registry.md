# Module: Master Settings, module flags, terminology, numbering

Backend app: `backend/core/settings_registry/` · Frontend: `frontend/src/features/settings_registry/` · Built in: 2.2 (numbering admin UI 13.3) · Status: see TODO.md

## Purpose
Everything a client can change without code. Each app registers setting definitions; values resolve Item → Warehouse → Organization → System → default. Also module flags, terminology overrides (bn/en labels) and number series.

## Users and permissions
| Role / permission | Can |
|---|---|
| `settings.config.view` | see effective settings and number series |
| `settings.config.manage` | change the organization's settings, module flags, terminology and number series (needs an organization-wide role) |
| Super Admin | system level |

## Entities
SettingDefinition (key `module.name`, type, default, allowed levels, secret flag, validation, bn/en label/help), SettingValue (level, org/warehouse/item, value; secrets encrypted), FeatureFlag (module flags), TerminologyOverride (key → text_en/text_bn), NumberSeries (org, doc type, fiscal year, prefix, pattern `{PREFIX}-{FY}-{SEQ:6}`, next value).
(Full columns: `docs/DATABASE.md`.)

## Workflow
No document state machine in this module.

## Business rules
1. Business behaviour reads settings only through `settings_registry.get()`; never from Django settings.
2. Secret values are encrypted and never returned by the API (shown as `********` / `has_value: true`).
3. Every change is audited and bumps the cache version.
4. Number allocation locks the series row inside the posting transaction: gap-free for posted documents.
5. Module flags hide menus and make the module's endpoints return 404 when off.

## Screens
| Screen | Route | Mockup | API used |
|---|---|---|---|
| Master Settings (generated, grouped by module, shows source level) | /admin/settings | theme.html#settings | `/settings/` |
| Modules | /admin/settings/modules | theme.html#settings | `/feature-flags/` |
| Terminology | /admin/settings/terminology | theme.html#settings | `/terminology/` |
| Numbering | /admin/settings/numbering | theme.html#settings | `/number-series/` |

**As built (2.4).** `frontend/src/features/settings_registry/`. A settings frame (sections on the left as in the mockup: General, E-mail, Notifications, Modules, Numbering, Terminology; a section shows only if the user holds its permission) wraps the pages. **General** is generated from `GET /settings/`: one card per module, one row per setting with its input by type (switch, number with the definition's limits, choice, multi-choice, text), the source of the effective value ("Product default", "Set for the whole system", "Set at Organization"), **Save** and **Reset to inherited** (sends `null`, which removes the override). A super admin gets a level switch (this organization / whole system). A secret setting is a password field that starts empty and only says that a value is saved. **Modules** switches a module for the organization (and resets it). **Terminology** lists the organization's wording and adds, edits or removes an override of any existing label (`namespace:path`, e.g. `menu:item.warehouses`). **Numbering** is basic: list, create, change prefix and pattern (preview and history are 13.3). The terminology overlay (`TerminologyOverlay`, mounted in the shell) merges the overrides into i18n after login and again whenever they change, and puts the product's wording back for a label whose override is removed; a key that does not exist in the product is ignored. `GET /display-settings/` feeds `org.date_format` and `org.bangla_digits` into `formatDateTime` and `localizeDigits`, so every screen follows them.

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| — | | | |

## Customization mechanisms (configuration only — D-009)
| Mechanism | Changes | Built in |
|---|---|---|
| Settings registry | behaviour switches/values per level | 2.2 |
| Module flags | procurement, outbound, custody, gate_pass, condemnation, rfid, ble, ai, sms on/off | 2.2 |
| Custom fields | extra typed fields on items, types, suppliers, warehouses, lots, units | 3.2 |
| Terminology | any UI label in en/bn (e.g. Warehouse → "Store"/"ভান্ডার") | 2.2 |
| Number series | prefix/pattern/reset per document type | 2.2 / 13.3 |
| Approval chains | steps, modes, approvers, conditions | 9.1 |
| Entitlements | who may request how much per period | 9.3 |
| Print & label templates | PDF layouts per document and language | 7.1 / 13.3 |
| Notification rules | event → recipients → channels → template | 2.3 |
| Report access & dashboard defaults | per role | 8.1 / 8.3 |
| Location levels, statuses, reason codes | warehouse tree names, extra inventory statuses, adjustment reasons | 4.1 / 5.1 |
| Industry profiles | versioned bundle of all of the above | 13.4 |

If a client need cannot be met by these, add a **generic** setting or feature (D-entry + sub-phase) — never client-specific code.

## Setting definitions (agents add rows as they register settings)
| Key | Type | Default | Levels | Sub-phase |
|---|---|---|---|---|
| `org.date_format` | choice DD/MM/YYYY, DD-MM-YYYY, DD MMM YYYY, YYYY-MM-DD | DD/MM/YYYY | system, org | 2.2 (built) |
| `org.bangla_digits` | bool | true | system, org | 2.2 (built) |
| `files.max_upload_mb` | int 1–25 | 10 | system, org | 2.2 (built) |
| `files.allowed_types` | multi choice of the sniffable types | all of them | system, org | 2.2 (built) |
| `masterdata.category_max_depth` | int 1–10 | 6 | system, org | 3.1 (built) |
| `masterdata.sku_mode` | choice AUTO, MANUAL | AUTO | system, org | 3.2 (built) |
| `inventory.capacity_check` | choice SOFT, HARD | SOFT | system, org, warehouse | 4.1 (built; read by `warehouses.selectors.ensure_capacity`, used by the posting service in 5.2) |
| `warehouses.maintenance_receipts` | bool | false | system, org, warehouse | 4.1 (built; a location under maintenance accepts receipts) |
| `inventory.allow_negative_stock` | bool | false | system, org, warehouse | 5.1 (built; copied to `InventoryBalance.allow_negative` and enforced by the posting service in 5.2; never for serialized items) |
| `inventory.allow_additional_opening` | bool | false | system, org, warehouse | 6.1 (opening stock may be posted again for an item that has it in the warehouse) |
| `valuation.average_scope` | choice ORGANIZATION / WAREHOUSE | ORGANIZATION | organization only | One average (or FIFO queue) per item for the organization or per warehouse; locked after the first posting (5.3) |
| `inventory.adjustment_approval` | bool | false | system, org, warehouse | 6.3 (an adjustment is posted by another person than wrote it; replaced by the engine of 9.1) |
| `inventory.transfer_approval` | bool | false | system, org, warehouse (source) | 6.5 (a transfer is approved, which reserves, before dispatch; replaced by the engine of 9.1) |
| `inventory.expiry_alert_days` | int 1–730 | 30 | system, org, warehouse | 6.7 (daily expiry digest) |
| `analytics.report_async_rows` | int ≥1 | 5000 | system, org | 8.3 (bigger reports run in the background) |
| `analytics.report_pdf_pages` | int ≥1 | 20 | system, org | 8.3 |
| `analytics.monthly_snapshot_day` | int 1–28 | 1 | system, org | 8.6 (day last month is snapshotted and mailed) |
| `inventory.oid_prefix` | text (capitals, digits, `/ _ -`, 1-20) | INV | organization only | Prefix of new OIDs (5.4) |
| `workflow.allow_self_approval` | bool | false | org | 9.1 |
| `workflow.reservation_expiry_days` | int 0–365 | 7 | org, warehouse | 9.4 |
| `workflow.reservation_shortage` | WAIT / PARTIAL | WAIT | org, warehouse | 9.4 |
| `workflow.collection_reminder_hours` | int 0–168 | 24 | org, warehouse | 9.4 |
| `workflow.custody_default_days` | int 0–3650 | 30 | org, warehouse | 9.6 |
| `workflow.allow_delegation` | bool | false | org | 9.1 |
| `workflow.reresolve_approvers` | bool | false | org | 9.1 |
| `workflow.reminder_hours` | int 0–720 | 24 | org | 9.1 |
| `workflow.adjustment.auto_approve_if_no_rule` | bool | false | org | 9.1 |
| `workflow.transfer.auto_approve_if_no_rule` | bool | false | org | 9.1 |
| `workflow.<document type>.optional_first_step` | bool | true | org, warehouse | CR-105 |
| `notifications.admin_bcc` | email | from `ADMIN_NOTIFICATION_EMAIL` | system, org | 2.3 |

## As built (2.2, backend; screens in 2.4)
- **Add a setting:** declare a `SettingDef` in your app's `settings_defs.py` (discovered at startup, no migration) and read it with `core.settings_registry.selectors.get(key, org=..., warehouse=..., item=...)`. Write it from code with `services.set_value`.
- **Cache:** non-secret values are cached in Redis per organization under a version that every change replaces. Secret values are never cached.
- **Gate a module's endpoints:** `permission_classes = [require_module("rfid"), RequiresPermission]` (`core.settings_registry.api.permissions`). All module flags are off by default.
- **Take a number:** `services.next_number(organization, "requisition", day, default_prefix="REQ")`, inside the `transaction.atomic()` that stores the document. The series row stays locked until that transaction ends, so a rollback returns the number.
- **Pattern tokens:** `{PREFIX}`, `{FY}` (fiscal year code, `2026-27`), `{YYYY}` (the year the fiscal year starts in), `{SEQ:n}`. Exactly one `{SEQ:n}` and at least one of `{FY}`/`{YYYY}`. A new fiscal year starts at 1 with the previous year's prefix and pattern.

## Open points
- Warehouse and item overrides resolve already, and the tables they name exist (3.2, 4.1), but no API sets them yet: TBD, no prompt owns it (`SettingValue.warehouse_id` / `item_id` stay plain ids, D-050).

- Identification (7.2): `identification.scan_prefix`, `identification.scan_suffix` (TEXT; system, organization): what a scanner adds before and after a code.
- Identification (7.4): `identification.scan_session_hours` (INT 1–168, default 12).

## Number patterns (CR-106, D-085)
Tokens: `{PREFIX}`, `{FY}`, `{YYYY}`, `{YY}`, `{MM}`, `{DD}`, `{WH}` (warehouse code; each warehouse then counts on its
own), and exactly one counter `{SEQ:n}` or `{###}`. Fixed text may be English or Bangla letters and digits, `/ _ . -`;
Bangla digits typed into a pattern are saved as Latin ones.

| Reset | The pattern must hold | `{YYYY}` / `{YY}` means |
|---|---|---|
| every fiscal year (default) | `{FY}`, `{YYYY}` or `{YY}` | the year the fiscal year starts in; the calendar year if the pattern has `{MM}` |
| every month | `{MM}` and a year | the calendar year |
| never | nothing | the calendar year |

A document type has one series. Changing prefix, pattern, reset or digits changes all its rows. Changing the reset
policy or adding/removing `{WH}` carries on from the highest counter, so a number cannot repeat (it may leave a gap).
Numbers are at most 40 characters and are stored with Latin digits; with digits "Bangla" the screens, the requisition
note and report exports show them in Bangla (in every language), and a whole number pasted in Bangla can be searched.
Object IDs (`inventory.unit`) stay Latin because they are printed as barcodes. Callers pass the document's warehouse to
`next_number(..., warehouse_id=…)`.
