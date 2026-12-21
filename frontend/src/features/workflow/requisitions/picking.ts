import type { Hold, Pick, RequisitionLine } from '@/api/requisitions';
import type { Resolved } from '@/api/scan';
import type { ScanMethod } from '@/components/scan/ScanInput';

/** One place the keeper takes from. */
export interface PickRow extends Hold {
  key: string;
  line: RequisitionLine;
  take: string;
  method: ScanMethod;
  scanned: string[];
}

const trimmed = (value: string) => value.replace(/\.?0+$/, '') || '0';

/** What is held, shared out over the lines that still wait for it. */
export function rowsFrom(lines: RequisitionLine[], holds: Hold[]): PickRow[] {
  const left = holds.map((h) => Number(h.qty));
  const rows: PickRow[] = [];
  for (const line of lines) {
    let wanted = Number(line.approved_base_qty) - Number(line.issued_base_qty);
    holds.forEach((hold, i) => {
      const free = left[i]!;
      if (wanted <= 0 || hold.item !== line.item || free <= 0) return;
      const take = Math.min(wanted, free);
      left[i] = free - take;
      wanted -= take;
      // six places, so that sums of decimals do not leave a tail
      rows.push({
        ...hold,
        key: `${line.id}:${i}`,
        line,
        take: trimmed(take.toFixed(6)),
        method: 'MANUAL',
        scanned: [],
      });
    });
  }
  return rows;
}

/** Mark what was scanned: the unit, else the lot, the item or the place. Another unit of the same item takes the
 * held one's row. Null: the scan is for nothing in this list. */
export function applyScan(
  rows: PickRow[],
  found: Resolved,
  value: string,
  method: ScanMethod,
): PickRow[] | null {
  const unseen = (row: PickRow) => !row.scanned.includes(value);
  const pick = (match: (row: PickRow) => boolean) =>
    rows.findIndex((r) => match(r) && r.scanned.length === 0) !== -1
      ? rows.findIndex((r) => match(r) && r.scanned.length === 0)
      : rows.findIndex((r) => match(r) && unseen(r));
  let index = -1;
  let swap: Partial<PickRow> = {};
  if (found.unit_id) {
    index = rows.findIndex((r) => r.unit === found.unit_id);
    if (index < 0 && found.location_id) {
      index = rows.findIndex(
        (r) => r.unit !== null && r.item === found.item_id && r.scanned.length === 0,
      );
      swap = {
        unit: found.unit_id,
        unit_oid: found.oid,
        location: found.location_id,
        location_code: found.location_code,
        lot: found.lot_id,
        lot_no: found.lot_no || null,
      };
    }
  } else if (found.lot_id) index = pick((r) => r.lot === found.lot_id);
  else if (found.item_id) index = pick((r) => r.item === found.item_id);
  else if (found.location_id) index = pick((r) => r.location === found.location_id);
  if (index < 0) return null;
  return rows.map((row, i) =>
    i === index
      ? {
          ...row,
          ...swap,
          method,
          scanned: row.scanned.includes(value) ? row.scanned : [...row.scanned, value],
        }
      : row,
  );
}

export const picksOf = (rows: PickRow[]): Pick[] =>
  rows
    .filter((r) => Number(r.take) > 0)
    .map((r) => ({
      line: r.line.id,
      location: r.location,
      qty: r.take,
      lot: r.lot,
      unit: r.unit,
      pool: r.pool,
      grade: r.grade,
      identification_method: r.method,
      scanned_values: r.scanned,
    }));
