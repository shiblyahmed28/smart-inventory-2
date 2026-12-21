import type { LabelTarget } from '@/api/labels';
import type { ScanMethod } from '@/components/scan/ScanInput';
import type { DocKind, DocumentLine, LineBody, Status } from '@/api/documents';

export interface Line {
  id: string;
  item: string | null;
  location: string | null;
  qty: string;
  uom: string;
  direction: 'IN' | 'OUT';
  status: string;
  to_status: string;
  /** CR-101. Empty: the default, or for a serialized unit the one it is in. */
  pool: string;
  grade: string;
  to_pool: string;
  to_grade: string;
  lot: string;
  lot_no: string;
  mfg_date: string;
  expiry_date: string;
  unit: string;
  serial_no: string;
  unit_cost: string;
  identification_method: ScanMethod;
  scanned_values: string[];
}

export const emptyLine = (): Line => ({
  id: crypto.randomUUID(),
  item: null,
  location: null,
  qty: '',
  uom: '',
  direction: 'IN',
  status: '',
  to_status: '',
  pool: '',
  grade: '',
  to_pool: '',
  to_grade: '',
  lot: '',
  lot_no: '',
  mfg_date: '',
  expiry_date: '',
  unit: '',
  serial_no: '',
  unit_cost: '',
  identification_method: 'MANUAL',
  scanned_values: [],
});

const plain = (qty: string) => (qty.includes('.') ? qty.replace(/\.?0+$/, '') : qty);

export const fromServer = (line: DocumentLine): Line => ({
  id: line.id,
  item: line.item,
  location: line.location,
  qty: plain(line.qty),
  uom: line.uom,
  direction: line.direction === 'OUT' ? 'OUT' : 'IN',
  status: line.status ?? '',
  to_status: line.to_status ?? '',
  pool: line.pool ?? '',
  grade: line.grade ?? '',
  to_pool: line.to_pool ?? '',
  to_grade: line.to_grade ?? '',
  lot: line.lot ?? '',
  lot_no: line.lot_no,
  mfg_date: line.mfg_date ?? '',
  expiry_date: line.expiry_date ?? '',
  unit: line.unit ?? '',
  serial_no: line.serial_no,
  unit_cost: line.unit_cost ? plain(line.unit_cost) : '',
  identification_method: line.identification_method ?? 'MANUAL',
  scanned_values: line.scanned_values ?? [],
});

/** Does the line take stock that is already there (and so picks an existing lot or unit)? */
export const takes = (kind: DocKind, line: Line): boolean =>
  kind === 'stock-out' ||
  kind === 'status-changes' ||
  kind === 'pool-moves' ||
  (kind === 'adjustments' && line.direction === 'OUT');

/** The status a line reads or writes when it names none. */
export const statusOf = (kind: DocKind, line: Line, statuses: Status[]): string =>
  line.status ||
  (statuses.find((s) => s.code === (kind === 'returns' ? 'RETURNED' : 'AVAILABLE'))?.id ?? '');

export const ready = (kind: DocKind, line: Line): boolean =>
  Boolean(line.item && /[1-9]/.test(line.qty)) &&
  // stock in and returns have a place of their own when none is chosen
  (kind === 'stock-in' || kind === 'returns' || Boolean(line.location)) &&
  (kind !== 'status-changes' || Boolean(line.to_status)) &&
  (kind !== 'pool-moves' || Boolean(line.to_pool || line.to_grade));

export function toBody(kind: DocKind, line: Line, statuses: Status[]): LineBody {
  const incoming = !takes(kind, line);
  const status = statusOf(kind, line, statuses);
  const all: LineBody = {
    item: line.item as string,
    qty: line.qty,
    uom: line.uom,
    location: line.location ?? '',
    ...(kind === 'adjustments' && { direction: line.direction }),
    ...(kind !== 'stock-in' && kind !== 'stock-out' && { status }),
    ...(kind === 'status-changes' && { to_status: line.to_status }),
    pool: line.pool,
    grade: line.grade,
    ...(kind === 'pool-moves' && { to_pool: line.to_pool, to_grade: line.to_grade }),
    ...(line.lot && { lot: line.lot }),
    ...(line.unit && { unit: line.unit }),
    ...(line.scanned_values.length > 0 && {
      identification_method: line.identification_method,
      scanned_values: line.scanned_values,
    }),
    ...(incoming && {
      lot_no: line.lot_no,
      mfg_date: line.mfg_date,
      expiry_date: line.expiry_date,
      serial_no: line.serial_no,
      unit_cost: line.unit_cost,
    }),
  };
  return Object.fromEntries(Object.entries(all).filter(([, v]) => v !== ''));
}

/** The sum of the quantities typed, when they are all in one unit; null when they cannot be added. */
export function totalQty(lines: Line[]): string | null {
  const filled = lines.filter((l) => /[1-9]/.test(l.qty));
  const units = new Set(filled.map((l) => l.uom || `base of ${l.item}`));
  if (units.size !== 1) return null;
  let sum = 0n; // millionths: quantities have six decimal places
  for (const { qty } of filled) {
    const [whole = '', part = ''] = qty.split('.');
    sum += BigInt(whole || '0') * 1_000_000n + BigInt(part.padEnd(6, '0').slice(0, 6));
  }
  const part = String(sum % 1_000_000n)
    .padStart(6, '0')
    .replace(/0+$/, '');
  return `${sum / 1_000_000n}${part && `.${part}`}`;
}

/** What a receipt puts on the shelf, each once: the unit where there is one, else the lot, else the item. */
export function labelTargets(
  lines: readonly { item: string; lot: string | null; unit: string | null }[],
): LabelTarget[] {
  const found = new Map<string, LabelTarget>();
  for (const line of lines) {
    const target: LabelTarget = line.unit
      ? { type: 'UNIT', id: line.unit }
      : line.lot
        ? { type: 'LOT', id: line.lot }
        : { type: 'ITEM', id: line.item };
    found.set(target.id, target);
  }
  return [...found.values()];
}
