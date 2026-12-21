# Review: Phase 7 (barcode, QR and scanning)

Date 2026-12-19, `phase-reviewer` agent, read-only, commits `phase-6..4f842af`. **Verdict: PASS WITH FIXES.** No blockers.

## Should fix (both done)
| # | Finding | Done |
|---|---|---|
| S1 | Under `Required`, a scanned serial number was no proof: mass rows showed valid and the post was refused | a unit's serial counts as its barcode (D-071); `test_a_scanned_serial_proves_its_unit_in_and_out`, `test_a_serial_proves_no_qr_code` |
| S2 | `Disabled` behaves like `Optional`, a departure from the concept without a D-entry | recorded in D-071 |

## Nice to have (left, noted)
- N1 one identifier query per scanned value under `Required` (backlog in TODO).
- N2 an identifier of an inactive item still resolves; posting refuses it.
- N3 an external barcode equal to another item's SKU wins over that SKU.
- N4 ZPL with both languages prints English only (module doc, open points).
- N5 `services/sessions.py` is close to 500 lines; split when it next grows.
- N6 no per-document cap on the total size of scanned values.
- N7 no scan on transfer receiving (backlog in TODO).
- N8 the audit, the review and their fixes ran on Sonnet 5.5, not Opus as CLAUDE.md asks.
- N9 `float` appears only in label layout sizes, never in a quantity or money.
