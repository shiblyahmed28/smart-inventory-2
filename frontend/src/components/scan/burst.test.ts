import { MAX_GAP_MS, key, noBurst, scanned } from './burst';

/** Type `text` with `gap` ms between keys, then Enter after the same gap. */
function typed(text: string, gap: number): boolean {
  let burst = noBurst();
  let time = 1000;
  for (let i = 0; i < text.length; i += 1) {
    burst = key(burst, time);
    time += gap;
  }
  return scanned(burst, text, time);
}

describe('scanner burst detection', () => {
  it('knows a scanner from a person', () => {
    expect(typed('INV-2026-000001', 8)).toBe(true);
    expect(typed('INV-2026-000001', 180)).toBe(false);
    expect(typed('ABC', MAX_GAP_MS)).toBe(true);
    expect(typed('ABC', MAX_GAP_MS + 1)).toBe(false);
    expect(typed('AB', 5)).toBe(false); // too short to tell
  });

  it('is not fooled by one pause, by pasted text or by a slow Enter', () => {
    let burst = noBurst();
    for (const at of [0, 5, 10, 900, 905]) burst = key(burst, at);
    expect(scanned(burst, 'ABCDE', 910)).toBe(false);
    expect(scanned(key(noBurst(), 0), 'PASTED-VALUE', 5)).toBe(false);
    let quick = noBurst();
    for (const at of [0, 5, 10]) quick = key(quick, at);
    expect(scanned(quick, 'ABC', 500)).toBe(false);
  });
});
