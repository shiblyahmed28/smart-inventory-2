# Module: Identification: barcode, QR and scanning

Backend app: `backend/apps/identification/` · Frontend: `frontend/src/features/identification/ (+ components/scan/)` · Built in: 7.1–7.4 · Status: see TODO.md

## Purpose
Labels and scanning on top of the identifier abstraction (BARCODE/QR/RFID/BLUETOOTH/OTHER) created in 5.4 (the table and `/identifiers/` belong to the inventory app, D-058). Code 128 and QR labels as PDF or ZPL, scanning with USB/Bluetooth scanners (keyboard mode) or the phone camera, identification policies, and mass stock in/out sessions on a phone.

## Users and permissions
| Role / permission | Can |
|---|---|
| `identification.label.print` | print labels |
| `identification.template.manage` | change label templates (organization-wide) |
| `identification.identifier.manage` | register external barcodes |
| `identification.policy.manage` | set Disabled/Optional/Required |
| `inventory.mass_stock_in.post`, `mass_stock_out.post` | mass sessions |

## Entities
LabelTemplate (size, fields, language), LabelPrintJob (history), IdentificationPolicy (technology, level org/warehouse/item type/item, value DISABLED/OPTIONAL/REQUIRED), ScanSession (+ lines with result VALID/ALREADY_ISSUED/NOT_FOUND/OUT_OF_SCOPE).
(Full columns: `docs/DATABASE.md`.)

## As built (7.1, D-069)
- `services/codes.py` (Code 128 by python-barcode, QR by segno), `services/printing.py`, `services/templates.py`; templates SMALL 50×25, LARGE 100×50, A4-3X8.
- An item's barcode is its SKU, a lot's `LOT-<12 hex>`; both are made the first time a label needs them and become the primary identifier. Units (OID) and locations (`LOC-…`) have theirs from creation.
- External barcodes are added on the item page (tab Barcodes) through `/identifiers/`; a value already in use is refused.
- Printing: item list, item page, lot list, unit page and drawer, location tree (a place and everything under it), posted stock-in documents.
- Adapter `LabelPrinterAdapter` (`file`, `mock`; env `LABEL_PRINTER_ADAPTER`). ZPL prints Bangla only on a printer with a Bangla font: TBD until a device is chosen.

## As built (7.2, D-070)
- `components/scan/`: `ScanInput` (wedge burst: every gap ≤ 50 ms and 3 characters or more; "keep ready" option; beep and vibration; `aria-live` result), `CameraScanner` (`BarcodeDetector`, else `@zxing/browser`; torch where the camera has one; needs HTTPS or localhost).
- A scan adds a line, counts up the line that already has the item and lot, takes a unit once and from the right warehouse, or puts a scanned place on the last line without one.
- Settings `identification.scan_prefix` / `scan_suffix`. Receiving a transfer and inspecting a return have no scan box (TBD).

## As built (7.3, D-071)
- Precedence item > item type > warehouse > organization; each technology on its own; nothing said = OPTIONAL.
- REQUIRED is checked by the posting service for lines a person entered (documents and transfer dispatch). The line must be marked SCAN or CAMERA and carry a code that names it (the unit's code for a unit, else the item's or lot's; an `SI:` value counts as QR, anything else as barcode; with both required, one of each).
- Not asked: opening stock, returns inspection, transfer receiving, reversals, system postings.
- DISABLED means not required, the same as OPTIONAL at posting; the scan box stays.

## As built (7.4, D-072)
- A session collects scans on the server and becomes one ordinary RECEIPT or ISSUE (reference = session number).
- Out: serialized units only, by OID or serial number. Already issued rows name the document it left on. Invalid rows are left out only when the person confirms.
- In: the first valid row's item, location, lot and cost apply to blank fields of later rows (lot and cost only for the same item); an override stays on its row. Serialized rows with no serial get only an OID.
- A session holds 500 rows and expires after `identification.scan_session_hours` (12).
- PWA: `manifest.webmanifest`, `sw.js` stores the page and built files for `/scan/*`; no offline posting.

## Workflow
No document state machine in this module.

## Business rules
1. Internal barcodes are authoritative and stay the primary identifier (D-062); supplier barcodes are extra identifiers.
2. QR payload `SI:<type>:<value>` — never personal data.
3. Policy precedence: item > item type > warehouse > organization. REQUIRED is enforced by the posting service, not only the UI.
4. With every policy DISABLED the whole system still works (no hardware).
5. Scan sessions live on the server (survive reload), expire after 12 h (setting) and post idempotently.

## Screens
| Screen | Route | Mockup | API used |
|---|---|---|---|
| Label print (bulk from lists) | /labels | theme.html#stock actions | `/labels/print/` |
| Scan box on every document form | /inventory/* | theme.html#issue | `/scan/resolve/` |
| Mass stock in / out (phone) | /scan/in, /scan/out | theme.html#scan | `/mass-stock-in/`, `/mass-stock-out/` |
| Identification policies | /admin/identification | theme.html#settings | `/identification-policies/` |

## Integrations / adapters
| Adapter | Interface | Demo | Real (later) |
|---|---|---|---|
| LabelPrinterAdapter | render(template, items) → PDF / ZPL | file download | Zebra network printer (later) |

## Open points
- ZPL prints Bangla only on a printer with a Bangla font: TBD until a device is chosen.
- No scan box on transfer receiving or return inspection: TBD.
- A scan counts up in the unit of measure the line shows.
- In ZPL a template with both languages prints English only.
- Real USB scanner, phone camera and install on a phone: not tried (no devices).
