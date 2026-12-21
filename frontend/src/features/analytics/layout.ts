import type { Placed } from '@/api/analytics';

export const COLUMNS = 12;

const overlap = (a: Placed, b: Placed) =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** The visible cards in reading order, each moved up as far as it goes: hidden ones leave no holes. */
export function compact(layout: Placed[]): Placed[] {
  const placed: Placed[] = [];
  const shown = layout.filter((x) => !x.hidden).sort((a, b) => a.y - b.y || a.x - b.x);
  for (const item of shown) {
    let next = { ...item, y: 0 };
    while (placed.some((other) => overlap(next, other))) next = { ...next, y: next.y + 1 };
    placed.push(next);
  }
  return placed;
}

/** What is saved: the cards as they now stand, the hidden ones below them. */
export function toSave(shown: Placed[], hidden: Placed[]): Placed[] {
  const bottom = shown.reduce((max, x) => Math.max(max, x.y + x.h), 0);
  return [
    ...shown.map((x) => ({ ...x, hidden: false })),
    ...hidden.map((x, i) => ({ ...x, x: 0, y: bottom + i, hidden: true })),
  ];
}
