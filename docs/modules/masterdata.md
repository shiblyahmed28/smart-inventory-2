# Module: Master data

Backend app: `backend/apps/masterdata/` · Frontend: `frontend/src/features/masterdata/` · Built in: 3.1–3.4 · Status: see TODO.md

## Purpose
Item master and everything it needs: units of measure and conversions, category tree, item types, brands, manufacturers, items/SKUs with typed custom fields, suppliers, and parties (receivers and customers).

## Users and permissions
| Role / permission | Can |
|---|---|
| `masterdata.item.view/create/edit` | items |
| `masterdata.category.manage`, `masterdata.uom.manage` | categories, types, UOMs |
| `masterdata.customfield.manage` | custom field definitions |
| `masterdata.supplier.view/manage`, `masterdata.party.manage` | suppliers and parties |

## Entities
UOM (class, symbol, decimals allowed), UOMConversion (generic or item-specific, factor NUMERIC(24,12)), Category (tree), ItemType (default tracking, UOM, returnable, custom field set), Brand, Manufacturer, Item (SKU, names bn/en, category, type, base/purchase/issue UOM, tracking BULK/LOT/SERIALIZED, returnable, shelf life, legacy code, has_movements), CustomFieldDefinition/Value, Supplier, Party (USER, EMPLOYEE, DEPARTMENT, OFFICE, EXTERNAL_PERSON, CONTRACTOR, ORGANIZATION, CUSTOMER, OTHER).
(Full columns: `docs/DATABASE.md`.)

## Workflow
No document state machine in this module.

## Business rules
1. Setup order is guided: UOM → categories → item types → items (setup checklist).
2. Conversions use Decimal; base quantities round HALF_UP at 6 dp; cross-class conversions only item-specific.
3. Tracking mode and base UOM are locked once the item has movements (service check + DB trigger).
4. Masters in use are deactivated, never deleted; deactivated masters cannot be used on new documents.
5. Search uses pg_trgm on name_en, name_bn, SKU and legacy code (Bangla fragments work).

## Screens
Built in 3.4 under `frontend/src/features/masterdata/`; every list is server-paged with search, an active filter and a column chooser, and every screen has loading, empty and error states and works at 360 px. Screens read with `masterdata.item.view` (suppliers `masterdata.supplier.view`); buttons for changing things are hidden without the matching manage permission (the API refuses anyway).

| Screen | Route | Mockup | API used |
|---|---|---|---|
| Units and conversions (two tabs) | `/units` | list pattern | `/uoms/`, `/uom-conversions/` |
| Categories (tree, drag to move; Move button for keyboard and phone) | `/categories` | theme.html#warehouse tree | `/categories/tree/`, `/categories/{id}/move/` |
| Item types | `/item-types` | list pattern | `/item-types/` |
| Brands, manufacturers | `/brands`, `/manufacturers` | list pattern | `/brands/`, `/manufacturers/` |
| Items list (search SKU, English or Bangla name, old code; filters; column chooser) | `/items` | list pattern | `/items/` |
| Item page: General · Units · Custom fields · Attachments · Audit · Stock (waits for 5.x) | `/items/{id}` | theme.html#item | `/items/{id}/`, `/uom-conversions/?item=`, `/attachments/`, `/audit-logs/` |
| Item form (custom fields built from the definitions) | `/items/new`, `/items/{id}/edit` | form pattern | `/items/`, `/custom-fields/` |
| Custom fields | `/admin/custom-fields` | list pattern | `/custom-fields/` |
| Suppliers (custom fields, attachments) | `/suppliers` | list pattern | `/suppliers/` |
| Receivers and customers | `/parties` | list pattern | `/parties/` |
| Setup checklist | `/admin/setup` | card list | counts from `/fiscal-years/`, `/uoms/`, `/categories/`, `/item-types/`, `/items/`, `/roles/`, `/email-config/`, the organization |

Shared pickers in `frontend/src/components/`: `ItemPicker` (SKU, name in either language, old code), `SupplierPicker`, `PartyPicker`; all are antd Form fields whose value is the id, search on the server as you type (debounced) and resolve the chosen record by id so its label always shows.

## As built (3.1)
Backend `apps/masterdata/`: `models.py`, `services.py` (all writes, audited; `convert()`), `selectors.py`, `api/` (one generic `MasterViewSet`), `permissions.py`, `settings_defs.py`, `seed.py`, `tests/`.
- **Who:** reading everything below needs `masterdata.item.view`; units and conversions need `masterdata.uom.manage`; categories, item types, brands and manufacturers need `masterdata.category.manage`. Changing them needs the permission organization-wide (master data is shared by the whole organization).
- **Codes** are capital letters, digits, `.`, `_`, `-` (up to 40), unique per organization, and never change. A UOM's class never changes either.
- **`convert(qty, from_uom, to_uom, item=None)`** returns a `Decimal` rounded half up at 6 places. It uses the item's own rule first, then the generic rule, in both directions (dividing by the factor, so BOX(12) to PCS and back is exact). Different classes convert only through an item's rule (the `item` of a conversion, a real FK since 3.2); otherwise 400 `no_conversion`. Rules do not chain. Whether a result may have decimals (`decimals_allowed`) is enforced by the posting service, not here.
- **Categories** are a tree with a materialized `path` (`/<id>/<id>/`). Depth limit: setting `masterdata.category_max_depth` (default 6). Moving a category under itself or a descendant is 400 `cycle`; the whole subtree's paths are rewritten in one transaction. A category with active sub-categories cannot be deactivated; a sub-category cannot be reactivated under a deactivated parent.
- **Deactivated** units, categories and similar cannot be chosen for new records (400 `inactive`), but a record that already uses one keeps working: an item type is only checked when its unit or category is being set to something new.
- **Item types** carry a default tracking mode, unit, category and "returnable" flag (the category default was added in 3.1, D-044). An identification policy can name an item type (7.3). Custom fields can be limited to one item type (3.2).
- **Demo data** (`seed_demo`, both demo organizations): 13 units with bn names, six conversions (BOX, DOZEN, PAIR to PCS; KG to G; L to ML; M to CM), categories Stationery > Paper, ICT Equipment, Electrical, item types Consumable, Asset, Spare part.

## As built (3.2)
Items, SKU generation, custom fields and item search. Writes: `create_item`, `update_item`, `set_item_active`, `create_custom_field`, `update_custom_field`, `set_custom_field_active`, `create_conversion(item=...)`; reads: `selectors.items`, `search_items`, `filter_items`, `custom_values_for`.
- **Who:** items are read with `masterdata.item.view`, created with `masterdata.item.create` and changed or deactivated with `masterdata.item.edit`; custom field definitions need `masterdata.customfield.manage`. All writes need the permission organization-wide (403 `scope_too_narrow` for a unit scope), as in 3.1.
- **SKU:** `<prefix>-<5 digits>`. The prefix is the `sku_prefix` of the item's category, or of the nearest parent that has one, else the item type's, else `ITM`. The counter is per organization and prefix, never resets by fiscal year, gives its number back when the item's transaction rolls back, and skips a SKU someone typed in. Setting `masterdata.sku_mode`: AUTO (default; a typed `sku` is accepted) or MANUAL (the SKU is required). A SKU never changes.
- **Units:** the base unit defaults to the item type's default unit; purchase and issue units default to the base unit. A purchase or issue unit must convert to the base unit (a generic rule or a rule of this item), else 400 `no_conversion`. The base unit and tracking mode can change until the item has a stock movement (`has_movements`, set by the posting service through `services.mark_has_movements`); after that the service answers 422 `locked_after_movements` and the database trigger refuses the same change.
- **Legacy code:** the code the organization used before (for example a BR PL number), unique per organization when set, searchable.
- **Custom fields:** definitions per entity (items; suppliers 3.3; warehouses 4.4 through `apply_custom_values`, which other apps call; lots and units later), optionally limited to one item type. Values arrive in the item body as `custom_fields` `{code: value}` and are checked together with the item, in the same transaction: type, choice list, existing own-organization target for references, required (a field is required for the item's type and for all types), unique (the definition row is locked while checking, so two simultaneous requests cannot both take a value). Errors are 400 with the path `custom_fields.<code>`. An empty value (`null`, `""`, `[]`) removes the value. A deactivated field is hidden, not required and not accepted; its values are kept. Entity, code, data type, reference target and item type of a definition never change; a choice that records use cannot be removed.
- **Search:** `?search=` matches fragments of the English or Bangla name, the SKU, the legacy code and searchable custom field values, in any case (`UPPER(col) LIKE UPPER('%term%')`, served by the trigram indexes). `?category=` includes sub-categories.
- **Demo data:** about 215 items per demo organization with Bangla names (the eight mockup items: A4 paper, ball pen, toner, laptop, ONU router, copper cable, register book, stapler, and their variants), categories with SKU prefixes (Stationery, Paper, ICT Equipment > Computers, Networking, Printing supplies; Electrical > Cables) and three custom fields (`warranty_months` for assets, `grade`, `pack_note`).
- **Not here:** stock and `has_movements` updates (5.x), barcodes (7.1), item-by-warehouse policies (built in 4.2, `modules/warehouses.md`), screens (3.4, built), import (3.5, built: `apps/imports`, see `modules/integration.md`). `standard_cost` is null in the item API for whoever neither sees stock values nor creates or edits items (8.1).

## As built (3.3)
Suppliers and receiver parties. Writes: `create_supplier`, `update_supplier`, `set_supplier_active`, `create_party`, `update_party`, `set_party_active`, **`party_for(obj)`**, and the two checks documents call, **`supplier_for_document`** and **`party_for_document`**; reads: `selectors.suppliers`, `filter_suppliers`, `parties`, `filter_parties`, `custom_values_for(rows, "SUPPLIER")`.
- **Who:** suppliers are read with `masterdata.supplier.view` and written with `masterdata.supplier.manage`; parties are read with `masterdata.item.view` (the person issuing stock picks the receiver, D-046) and written with `masterdata.party.manage`. Writes need the permission organization-wide, as in 3.1.
- **Suppliers:** code (never changes), names, contact person, phone, mobile, e-mail, address, TIN, BIN, a manual 1–5 rating and typed custom fields. No bank account numbers are stored. A deactivated supplier stays editable and visible in history but `supplier_for_document()` rejects it for a new document (400 `inactive`; `None` is allowed because a receipt may have no supplier; another organization's supplier is 400 `not_found`). `FUTURE(10.x)`: supplier evaluation.
- **Parties:** nine types (CONCEPT §47). USER, EMPLOYEE, DEPARTMENT and OFFICE may be **linked** to a user, an employee or an organization unit; a linked party keeps no name or contact of its own and shows the linked record's current ones, so renaming an employee renames the party everywhere. The other types (external person, contractor, organization, customer or site, other) carry their own names. The type and the link never change. One party per record. A party named on a new document goes through `party_for_document()` (own organization and active).
- **`party_for(obj, organization=None, actor=None)`** returns the party of a user (needs `organization`, and a membership), employee or unit and makes it the first time (a unit is an OFFICE when its type is OFFICE, else a DEPARTMENT). It needs no permission of its own (the document that calls it has been authorised), works for deactivated records because history refers to them, is safe when two requests make the same party at once, and audits the first creation (actor, or the system).
- **Search:** `?search=` on parties also searches the linked record (employee number, names, phone; unit code and names; user name and e-mail); suppliers search code, names, contact, phone, mobile, e-mail, TIN and BIN.
- **Custom fields** of entity SUPPLIER work like item fields (3.2): checked in the same transaction, errors with `custom_fields.<code>`, required, unique, searchable.
- **Demo data:** 15 suppliers per organization with Bangla names, a payment-terms choice and a unique trade licence number; a party for every organization unit and every employee (made through `party_for`), five customers or sites, two contractors and one external person.
- **Not here:** supplier evaluation `FUTURE(10.x)`, purchase documents (10.x), screens (3.4).

## As built (3.4)
- **One generic list-and-dialog page** (`MasterListPage`) serves units, item types, brands, manufacturers and suppliers; parties and items have their own pages because of links and tabs. The code is typed once and shown read-only afterwards (the API never changes it); a change never sends it.
- **Locked fields:** on the item form, tracking mode and base unit are disabled when `has_movements` is true, with the sentence from the mockup (EN and BN) and "locked after first movement" beside the base unit on the Units tab. The server still refuses with 422 `locked_after_movements`.
- **Custom fields on the form:** the definitions that apply (entity ITEM, active, for every type or the chosen type) are fetched and rendered by data type (text, number, date, yes/no, one or many choices, reference to item / category / brand / manufacturer). Values live under `custom_fields.<code>`; a server error for `custom_fields.<code>` is shown under that field. Fields left untouched are not sent, so a stored value is never cleared by accident; an emptied field is sent as null.
- **Attachments:** items (`masterdata.item`) and suppliers (`masterdata.supplier`) are registered as attachment owners in `apps.py` (organization-wide, so a unit-scoped member gets 404), using the files module of 2.1 and the shared `AttachmentList`.
- **Setup checklist:** each step's Done / To do mark comes from real data (organization legal name, a fiscal year, e-mail configured, counts of units, categories, item types, items, roles). Opening stock is listed as "Later phase" (`FUTURE(6.1)`); it is never faked as done. A step links to its screen only when the person may open it.
- Not in 3.4: import (built in 3.5; the Items page and the checklist now point to `/admin/imports`), warehouses (4.3), label printing and the stock tab (5.x).

## Feet and inches (CR-103, D-087)
A unit with `display_format = ft-in` keeps decimal feet in the database and writes them as `712′-6″` (Bangla digits in
Bangla) on screens, in report PDFs and on the requisition note. Excel keeps the number and adds an "(ft-in)" text
column beside it. Quantity boxes for transactions accept `712'-6"`, `712-6` or `712.5`. Code: `core/common/lengths.py`
and `frontend/src/i18n/lengths.ts`.

Not covered (still decimals): item policy limits, mass stock in, entitlement rules, conversion factors, import files,
CSV exports and totals that may mix units.

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| — | | | |

## Open points
- none
