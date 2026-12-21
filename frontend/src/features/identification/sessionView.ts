import type { ScanRow } from '@/api/sessions';

/** What a row will receive: its own values, else the first valid row's (the server's rule, shown here). */
export function effective(row: ScanRow, first: ScanRow) {
  const item = row.item ?? first.item;
  const same = item === first.item;
  return {
    item,
    itemCode: row.item ? row.item_code : first.item_code,
    nameEn: row.item ? row.item_name_en : first.item_name_en,
    nameBn: row.item ? row.item_name_bn : first.item_name_bn,
    location: row.location_code || first.location_code,
    lot: row.lot_no || (same ? first.lot_no : ''),
    cost: row.unit_cost ?? (same ? first.unit_cost : null),
    qty: row.qty,
  };
}

export function counters(rows: ScanRow[]) {
  const count = (...results: string[]) => rows.filter((r) => results.includes(r.result)).length;
  return {
    scanned: rows.length,
    valid: count('VALID'),
    issued: count('ALREADY_ISSUED'),
    missing: count('NOT_FOUND', 'OUT_OF_SCOPE'),
  };
}
