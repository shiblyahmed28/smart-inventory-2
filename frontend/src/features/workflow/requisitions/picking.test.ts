import { describe, expect, it } from 'vitest';
import type { Hold, RequisitionLine } from '@/api/requisitions';
import type { Resolved } from '@/api/scan';
import { applyScan, picksOf, rowsFrom } from './picking';
import { entitlementOf, typedCode } from './common';

const line = (more: Partial<RequisitionLine> = {}) =>
  ({
    id: 'l1',
    item: 'i1',
    approved_base_qty: '5.000000',
    issued_base_qty: '1.000000',
    entitlement: [],
    ...more,
  }) as RequisitionLine;
const hold = (more: Partial<Hold> = {}) =>
  ({ item: 'i1', location: 'a', lot: null, unit: null, qty: '3.000000', ...more }) as Hold;
const found = (more: Partial<Resolved>) =>
  ({
    item_id: null,
    lot_id: null,
    unit_id: null,
    location_id: null,
    lot_no: '',
    ...more,
  }) as Resolved;

describe('picking', () => {
  it('shares what is held over what is still to issue', () => {
    const rows = rowsFrom([line()], [hold(), hold({ location: 'b' }), hold({ item: 'other' })]);
    expect(rows.map((r) => [r.location, r.take])).toEqual([
      ['a', '3'],
      ['b', '1'],
    ]);
    expect(picksOf([{ ...rows[0]!, take: '0' }, rows[1]!])).toHaveLength(1);
  });

  it('marks what was scanned and refuses what is not listed', () => {
    const rows = rowsFrom([line()], [hold(), hold({ location: 'b' })]);
    const once = applyScan(rows, found({ item_id: 'i1' }), 'SKU', 'SCAN')!;
    const twice = applyScan(once, found({ item_id: 'i1' }), 'SKU', 'SCAN')!;
    expect(once.map((r) => r.scanned)).toEqual([['SKU'], []]);
    expect(twice.map((r) => r.method)).toEqual(['SCAN', 'SCAN']);
    expect(applyScan(rows, found({ item_id: 'no' }), 'X', 'SCAN')).toBeNull();
    expect(applyScan(rows, found({ location_id: 'b' }), 'B', 'CAMERA')![1]!.method).toBe('CAMERA');
  });

  it('takes another unit of the same item in place of the held one', () => {
    const rows = rowsFrom([line()], [hold({ unit: 'u1', qty: '1.000000' })]);
    const other = found({ unit_id: 'u2', item_id: 'i1', location_id: 'c', oid: 'INV-2' });
    const [row] = applyScan(rows, other, 'INV-2', 'SCAN')!;
    expect([row!.unit, row!.location]).toEqual(['u2', 'c']);
  });

  it('shows the strongest entitlement answer', () => {
    const hit = (mode: string, over: boolean) => ({ mode, over }) as never;
    expect(entitlementOf(line())).toBe('none');
    expect(entitlementOf(line({ entitlement: [hit('BLOCK', false)] }))).toBe('within');
    expect(entitlementOf(line({ entitlement: [hit('WARN', true), hit('BLOCK', true)] }))).toBe(
      'over',
    );
  });
});

describe('typedCode', () => {
  it('takes Bangla and Latin digits and nothing else', () => {
    expect(typedCode('১২ 3-৪৫6x')).toBe('123456');
  });
});
