/** A keyboard-wedge scanner types a whole code in a few milliseconds per key and ends with Enter; a person cannot.
 * Kept apart from the component so the timing rule can be tested with made-up keys. */

export const MAX_GAP_MS = 50;
export const MIN_SCAN_LENGTH = 3;

export interface Burst {
  length: number;
  last: number;
  slowest: number;
}

export const noBurst = (): Burst => ({ length: 0, last: 0, slowest: 0 });

/** One printable key at `time` (ms). A long pause starts the count again. */
export function key(burst: Burst, time: number): Burst {
  if (burst.length === 0) return { length: 1, last: time, slowest: 0 };
  const gap = time - burst.last;
  return { length: burst.length + 1, last: time, slowest: Math.max(burst.slowest, gap) };
}

/** Was the text ended by Enter at `time` scanned? All of it has to have arrived fast. */
export function scanned(burst: Burst, text: string, time: number): boolean {
  return (
    burst.length >= MIN_SCAN_LENGTH &&
    burst.length >= text.length &&
    burst.slowest <= MAX_GAP_MS &&
    time - burst.last <= MAX_GAP_MS
  );
}
