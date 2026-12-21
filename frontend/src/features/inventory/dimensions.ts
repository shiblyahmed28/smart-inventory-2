import type { useDimensions } from '@/api/pools';

// Pool and grade of a stock row (CR-101): shown where there is a choice, and on a line that changed them even if the
// other pool is no longer active.

interface Held {
  pool_code?: string;
  grade_code?: string;
  to_pool_code?: string | null;
  to_grade_code?: string | null;
}
type Shown = Pick<ReturnType<typeof useDimensions>, 'showPool' | 'showGrade'>;

const changed = (from?: string, to?: string | null) => Boolean(to) && to !== from;
const path = (from?: string, to?: string | null) =>
  changed(from, to) ? `${from} → ${to}` : (from ?? '—');

/** The same, as one short text behind a place: " · PETTY · USED"; empty when there is nothing to choose. */
export const heldIn = (row: Held, dims: Shown): string =>
  [dims.showPool && row.pool_code, dims.showGrade && row.grade_code]
    .filter(Boolean)
    .map((code) => ` · ${code}`)
    .join('');

export function dimensionColumns<T extends Held>(
  lines: T[],
  dims: Shown,
  t: (key: string) => string,
) {
  const pool = dims.showPool || lines.some((l) => changed(l.pool_code, l.to_pool_code));
  const grade = dims.showGrade || lines.some((l) => changed(l.grade_code, l.to_grade_code));
  return [
    ...(pool
      ? [
          {
            title: t('columns.pool'),
            key: 'pool',
            render: (_: unknown, l: T) => path(l.pool_code, l.to_pool_code),
          },
        ]
      : []),
    ...(grade
      ? [
          {
            title: t('columns.grade'),
            key: 'grade',
            render: (_: unknown, l: T) => path(l.grade_code, l.to_grade_code),
          },
        ]
      : []),
  ];
}
