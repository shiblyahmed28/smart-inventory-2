import { contrastRatio, isAcceptableBrand, normalizeHex } from './contrast';
import { THEMES, THEME_IDS, cssVariables } from './tokens';

describe('contrast', () => {
  it('computes known ratios', () => {
    expect(contrastRatio('#000000', '#FFFFFF')).toBeCloseTo(21, 1);
    expect(contrastRatio('#FFFFFF', '#FFFFFF')).toBeCloseTo(1, 5);
  });

  it('rejects a brand colour below 4.5:1 and accepts one above it', () => {
    expect(isAcceptableBrand('#FFEB3B')).toBe(false); // light yellow
    expect(isAcceptableBrand('#1F4E79')).toBe(true); // Classic primary
    expect(isAcceptableBrand('not-a-colour')).toBe(false);
  });

  it('normalizes hex input', () => {
    expect(normalizeHex('#abc')).toBe('#AABBCC');
    expect(normalizeHex('1f4e79')).toBe('#1F4E79');
    expect(normalizeHex('#12')).toBeNull();
  });

  it('Classic and Green primaries pass 4.5:1 on white; the mockup Light primary (#1677FF) does not', () => {
    // The 4.5:1 rule gates brand/user overrides. Light keeps the mockup value (Ant Design default blue, ~3.98:1):
    // recorded in docs/mockup/README.md so it is a known, visible deviation rather than a silent one.
    expect(isAcceptableBrand(THEMES.classic.primary)).toBe(true);
    expect(isAcceptableBrand(THEMES.green.primary)).toBe(true);
    expect(isAcceptableBrand(THEMES.light.primary)).toBe(false);
    expect(contrastRatio(THEMES.light.primary)).toBeGreaterThan(3.9);
  });
});

describe('tokens', () => {
  it('has the four themes, Classic first (default)', () => {
    expect(THEME_IDS).toEqual(['classic', 'light', 'dark', 'green']);
  });

  it('matches the values of docs/mockup/README.md', () => {
    expect(THEMES.classic.primary).toBe('#1F4E79');
    expect(THEMES.light.primary).toBe('#1677FF');
    expect(THEMES.dark.bg).toBe('#121417');
    expect(THEMES.green.sidebarBg).toBe('#123A1A');
    expect(THEMES.dark.chart).toEqual(['#4096FF', '#36CFC9', '#E3B341', '#B37FEB', '#73D13D']);
  });

  it('every theme defines the same CSS variables, named as in the mockup', () => {
    const names = Object.keys(cssVariables(THEMES.classic)).sort();
    expect(names).toContain('--color-primary');
    expect(names).toContain('--color-sidebar-active-bg');
    expect(names).toContain('--chart-5');
    for (const id of THEME_IDS) expect(Object.keys(cssVariables(THEMES[id])).sort()).toEqual(names);
  });

  it('the four themes differ in the primary colour', () => {
    const primaries = new Set(THEME_IDS.map((id) => THEMES[id].primary));
    expect(primaries.size).toBe(4);
  });
});
