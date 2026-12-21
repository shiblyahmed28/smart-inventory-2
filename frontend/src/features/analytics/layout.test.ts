import { compact, toSave } from './layout';

const card = (code: string, x: number, y: number, hidden = false) => ({
  code,
  x,
  y,
  w: 6,
  h: 2,
  hidden,
});

describe('dashboard layout', () => {
  it('closes the hole a hidden card leaves and keeps the reading order', () => {
    const shown = compact([card('c', 0, 4), card('a', 0, 0, true), card('b', 6, 0)]);
    expect(shown.map((x) => [x.code, x.x, x.y])).toEqual([
      ['b', 6, 0],
      ['c', 0, 0],
    ]);
  });

  it('never stacks two cards on each other', () => {
    const shown = compact([card('a', 0, 0), card('b', 0, 1)]);
    expect(shown.map((x) => x.y)).toEqual([0, 2]);
  });

  it('saves hidden cards below the others, marked', () => {
    const saved = toSave([card('a', 0, 0)], [card('b', 6, 0)]);
    expect(saved.map((x) => [x.code, x.y, x.hidden])).toEqual([
      ['a', 0, false],
      ['b', 2, true],
    ]);
  });
});
