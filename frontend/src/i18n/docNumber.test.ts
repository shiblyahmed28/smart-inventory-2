import { afterEach, describe, expect, it } from 'vitest';
import { canonicalSearch, formatDocNo, setBanglaNumberShapes } from './digits';

describe('document numbers (CR-106)', () => {
  afterEach(() => setBanglaNumberShapes([]));

  it('shows Bangla digits only for the series that ask for them', () => {
    setBanglaNumberShapes(['^REQ/\\d{4}/\\d{3,}$']);
    expect(formatDocNo('REQ/2026/007')).toBe('REQ/২০২৬/০০৭');
    expect(formatDocNo('TRF-2026-000001')).toBe('TRF-2026-000001');
  });

  it('searches with Latin digits for a whole number pasted in Bangla', () => {
    setBanglaNumberShapes(['^REQ/\\d{4}/\\d{3,}$']);
    expect(canonicalSearch('REQ/২০২৬/০০৭')).toBe('REQ/2026/007');
    expect(canonicalSearch('কলম ২')).toBe('কলম ২');
  });
});
