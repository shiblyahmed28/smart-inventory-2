import type { Resolved } from '@/api/scan';
import type { DocKind } from '@/api/documents';
import type { ScanMethod } from '@/components/scan/ScanInput';
import { emptyLine, takes } from './lines';
import type { Line } from './lines';

export interface Applied {
  lines: Line[];
  ok: boolean;
  /** A key under `identification:scan` and its values. */
  message: 'added' | 'more' | 'place' | 'noPlaceLine' | 'otherWarehouse' | 'already';
  name: string;
  qty?: string;
}

/** One more of a decimal quantity, without floating point. */
export function plusOne(qty: string): string {
  const [whole = '', part] = qty.split('.');
  return `${BigInt(whole || '0') + 1n}${part ? `.${part}` : ''}`;
}

/** Put what was scanned on the lines: a new line, one more on the line that already has it, or a line's place. */
export function applyScan(
  lines: Line[],
  found: Resolved,
  method: ScanMethod,
  scannedValue: string,
  kind: DocKind,
  warehouse: string,
  name: string,
): Applied {
  const mark = (line: Line): Line => ({
    ...line,
    identification_method: method === 'MANUAL' ? line.identification_method : method,
    scanned_values: [...line.scanned_values, scannedValue].slice(-500),
  });
  const refuse = (message: Applied['message']): Applied => ({ lines, ok: false, message, name });
  const put = (index: number, line: Line, message: Applied['message']): Applied => ({
    lines: lines.map((l, i) => (i === index ? mark(line) : l)),
    ok: true,
    message,
    name,
    qty: line.qty,
  });

  if (found.target_type === 'LOCATION') {
    if (found.warehouse_id !== warehouse) return refuse('otherWarehouse');
    const index = lines.map((l) => Boolean(l.item && !l.location)).lastIndexOf(true);
    const line = lines[index];
    if (!line) return refuse('noPlaceLine');
    return put(index, { ...line, location: found.location_id }, 'place');
  }

  const incoming = !takes(kind, { ...emptyLine() });
  if (found.unit_id && !incoming && found.warehouse_id !== warehouse) {
    return refuse('otherWarehouse');
  }
  if (found.unit_id && lines.some((l) => l.unit === found.unit_id)) return refuse('already');

  const same = lines.findIndex(
    (l) =>
      l.item === found.item_id &&
      !found.unit_id &&
      !l.unit &&
      l.lot === (found.lot_id ?? '') &&
      !l.serial_no,
  );
  const present = lines[same];
  // a serialized item is one line per unit: its barcode alone never counts up
  if (present && found.tracking_mode !== 'SERIALIZED') {
    return put(same, { ...present, qty: plusOne(present.qty || '0') }, 'more');
  }

  const fresh: Line = {
    ...emptyLine(),
    item: found.item_id,
    qty: '1',
    lot: found.lot_id ?? '',
    unit: found.unit_id ?? '',
    location: found.unit_id && !incoming ? found.location_id : null,
  };
  const free = lines.findIndex((l) => !l.item);
  if (free >= 0) {
    return put(free, { ...fresh, id: (lines[free] as Line).id }, 'added');
  }
  return { lines: [...lines, mark(fresh)], ok: true, message: 'added', name, qty: fresh.qty };
}
