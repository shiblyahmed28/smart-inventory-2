import { afterEach, describe, expect, it } from 'vitest';
import { formatQty } from './decimal';
import { formatFtIn, parseFtIn, setFtInUnits } from './lengths';

afterEach(() => setFtInUnits([]));

describe('feet and inches (CR-103)', () => {
  it.each([
    [`712'-6"`, '712.5'],
    ['712′-6″', '712.5'],
    ['712-6', '712.5'],
    ['712.5', '712.5'],
    [`712'`, '712'],
    ['6"', '0.5'],
    ['712-6.5', '712.541667'],
    ['৭১২-৬', '712.5'],
    ['-1-6', '-1.5'],
  ])('reads %s', (text, feet) => expect(parseFtIn(text)).toBe(feet));

  it.each(['', 'abc', '712-12', '7-6-1', '1,5'])('refuses %s', (text) =>
    expect(parseFtIn(text)).toBeNull(),
  );

  it.each([
    ['712.500000', '712′-6″'],
    ['712.541667', '712′-6.5″'],
    ['2.999999', '3′-0″'],
    ['-1.5', '-1′-6″'],
  ])('writes %s', (feet, text) => expect(formatFtIn(feet)).toBe(text));

  it('round-trips every eighth of an inch', () => {
    for (let eighths = 0; eighths < 288; eighths += 1) {
      const stored = parseFtIn(`${Math.floor(eighths / 96)}-${(eighths % 96) / 8}`)!;
      expect(parseFtIn(formatFtIn(stored))).toBe(stored);
    }
  });

  it('is used by formatQty only for such a unit, in Bangla digits in Bangla', () => {
    setFtInUnits(['FT']);
    expect(formatQty('712.5', 'en', 'FT')).toBe('712′-6″');
    expect(formatQty('712.5', 'bn', 'FT')).toBe('৭১২′-৬″');
    expect(formatQty('712.5', 'en', 'M')).toBe('712.5');
    expect(formatQty('712.5', 'en')).toBe('712.5');
  });
});
