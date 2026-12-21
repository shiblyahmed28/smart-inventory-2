import { dimensionColumns, heldIn } from './dimensions';

const t = (key: string) => key;
const none = { showPool: false, showGrade: false };
const line = { pool_code: 'GENERAL', grade_code: 'STANDARD' };

describe('pool and grade of a stock line', () => {
  it('shows nothing while there is nothing to choose', () => {
    expect(dimensionColumns([line], none, t)).toEqual([]);
    expect(heldIn(line, none)).toBe('');
  });

  it('shows only what a move changed, also when its pool is no longer active', () => {
    const moved = { ...line, to_pool_code: 'PETTY', to_grade_code: 'STANDARD' };
    const columns = dimensionColumns([moved], none, t);
    expect(columns.map((c) => c.key)).toEqual(['pool']);
    expect(columns[0]!.render(null, moved)).toBe('GENERAL → PETTY');
  });

  it('names the held pool and grade where there is a choice', () => {
    const all = { showPool: true, showGrade: true };
    expect(heldIn(line, all)).toBe(' · GENERAL · STANDARD');
    const columns = dimensionColumns([line], all, t);
    expect(columns.map((c) => c.render(null, line))).toEqual(['GENERAL', 'STANDARD']);
  });
});
