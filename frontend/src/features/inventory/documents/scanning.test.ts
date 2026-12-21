import type { Resolved } from '@/api/scan';
import { emptyLine } from './lines';
import { applyScan, plusOne } from './scanning';

const found: Resolved = {
  target_type: 'ITEM',
  value: 'CAB-1',
  item_id: 'i1',
  item_code: 'CAB-1',
  item_name_en: 'Cable',
  item_name_bn: '',
  tracking_mode: 'BULK',
  lot_id: null,
  lot_no: '',
  unit_id: null,
  oid: '',
  location_id: null,
  location_code: '',
  warehouse_id: null,
};
const unit: Resolved = {
  ...found,
  target_type: 'UNIT',
  tracking_mode: 'SERIALIZED',
  unit_id: 'u1',
  location_id: 'p1',
  warehouse_id: 'w1',
};
const place: Resolved = {
  ...found,
  target_type: 'LOCATION',
  item_id: null,
  location_id: 'p2',
  warehouse_id: 'w1',
};

const scan = (lines: ReturnType<typeof emptyLine>[], what: Resolved, warehouse = 'w1') =>
  applyScan(lines, what, 'SCAN', what.value, 'stock-out', warehouse, 'x');

describe('scanned lines', () => {
  it('fills the empty line, then counts it up and remembers the scans', () => {
    const first = scan([emptyLine()], found);
    expect(first.lines).toHaveLength(1);
    expect(first.lines[0]).toMatchObject({ item: 'i1', qty: '1', identification_method: 'SCAN' });
    const second = scan(first.lines, found);
    expect(second).toMatchObject({ message: 'more', qty: '2' });
    expect(second.lines[0]?.scanned_values).toEqual(['CAB-1', 'CAB-1']);
    expect(plusOne('2.500000')).toBe('3.500000');
  });

  it('adds a line for another item and takes a unit only once, from this warehouse', () => {
    const one = scan([emptyLine()], found).lines;
    const two = scan(one, unit);
    expect(two.lines[1]).toMatchObject({ unit: 'u1', location: 'p1', qty: '1' });
    expect(scan(two.lines, unit)).toMatchObject({ ok: false, message: 'already' });
    expect(scan(one, unit, 'w2')).toMatchObject({ ok: false, message: 'otherWarehouse' });
  });

  it('puts a scanned place on the last line without one', () => {
    expect(scan([emptyLine()], place)).toMatchObject({ ok: false, message: 'noPlaceLine' });
    const lines = scan(scan([emptyLine()], found).lines, place).lines;
    expect(lines[0]?.location).toBe('p2');
  });
});
