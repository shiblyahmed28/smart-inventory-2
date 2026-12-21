# Review — Phase 5

Date: 2026-12-19 · `phase-reviewer` (Opus) at `281896f`. It read code and tests; the gates were run separately.
Verdict: **PASS WITH FIXES** (no blockers).

## Should fix before closing
- [S1] `0008` trigger accepts a DRAFT reversal as the link (`test_triggers.py` asserts it).
- [S2] Inventory notifications link to `/inventory/movements`, which does not exist (`apps/inventory/events.py`).
- [S3] A warehouse-limited user can change a lot (or register its identifier) whose stock is only in another warehouse.
- [S4] `counts_as_stock` is never applied: LOST / DISPOSED stock is in the enquiry's totals and value.
- [S5] `test_stock_presence.py` writes balances directly.

## Nice to have
- [N1] D-056 lock order omits the organization lock, unit rows and the OID number series.
- [N2] `attach` / `detach` and a posting can deadlock; `attach` is not retried.
- [N3] An external primary identifier replaces the internal one, unaudited; deactivating it leaves no primary (open question).
- [N4] DATABASE.md line for the trigger and "TC-LED-01..30" mentions are out of date.
- [N5] `make e2e` adds permanent ledger rows to whatever database the stack uses.
- [N6] Totals add up different base units (as the mockup footer does).
- [N7] `FUTURE(TBD)` is not a sub-phase id.

## Verified OK
One posting path, locking and atomicity, decimals, negative-stock rules, idempotency, reversal and valuation restore,
scope and value visibility, organization isolation, migrations and triggers, mandatory stock tests, theme tokens and
page states, D-055..D-060, no scope creep.

## Resolution (2026-12-19)
S1–S5 fixed in `b00e5d8` (migration `0009`, D-061), each with a test; N4 (docs) fixed in the same commit. N1, N2, N3, N5,
N6 are listed under "Open points" in `docs/modules/inventory.md`; N7 is left as is. All gates rerun green.
