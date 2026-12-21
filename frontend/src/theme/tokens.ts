// Design tokens of the four themes. Source: docs/mockup/README.md (values) and docs/mockup/theme.html.
// This is the ONLY place colour values live (AGENTS.md). Everything else reads CSS variables or antd tokens.
export type ThemeId = 'classic' | 'light' | 'dark' | 'green';
export const THEME_IDS: readonly ThemeId[] = ['classic', 'light', 'dark', 'green'] as const;

export interface ThemeTokens {
  primary: string;
  primaryDark: string;
  primarySoft: string;
  secondary: string;
  bg: string;
  surface: string;
  surface2: string;
  text: string;
  muted: string;
  border: string;
  sidebarBg: string;
  sidebarText: string;
  sidebarActive: string;
  sidebarActiveBg: string;
  success: string;
  warning: string;
  danger: string;
  info: string;
  successSoft: string;
  warningSoft: string;
  dangerSoft: string;
  infoSoft: string;
  chart: readonly [string, string, string, string, string];
}

const classic: ThemeTokens = {
  primary: '#1F4E79',
  primaryDark: '#163A5B',
  primarySoft: '#E6EEF6',
  secondary: '#C8102E',
  bg: '#F3F5F8',
  surface: '#FFFFFF',
  surface2: '#F8FAFC',
  text: '#1B2430',
  muted: '#5B6878',
  border: '#DDE3EA',
  sidebarBg: '#0F2740',
  sidebarText: '#C9D6E3',
  sidebarActive: '#FFFFFF',
  sidebarActiveBg: '#1F4E79',
  success: '#2E7D32',
  warning: '#B26A00',
  danger: '#C62828',
  info: '#1565C0',
  successSoft: '#E8F5E9',
  warningSoft: '#FFF4E0',
  dangerSoft: '#FDECEC',
  infoSoft: '#E7F0FB',
  chart: ['#1F4E79', '#3B8EA5', '#C99A2E', '#8C5A9E', '#5B8C3A'],
};

// Light, Dark and Green override only what the mockup overrides; the rest cascades from Classic, as in theme.html.
export const THEMES: Record<ThemeId, ThemeTokens> = {
  classic,
  light: {
    ...classic,
    primary: '#1677FF',
    primaryDark: '#0958D9',
    primarySoft: '#E6F0FF',
    secondary: '#13A8A8',
    bg: '#F5F7FA',
    surface2: '#FAFBFC',
    text: '#1F2329',
    muted: '#646A73',
    border: '#E4E7EC',
    sidebarBg: '#FFFFFF',
    sidebarText: '#3D4450',
    sidebarActive: '#1677FF',
    sidebarActiveBg: '#E6F0FF',
    chart: ['#1677FF', '#13A8A8', '#FAAD14', '#722ED1', '#52C41A'],
  },
  dark: {
    ...classic,
    primary: '#4096FF',
    primaryDark: '#1677FF',
    primarySoft: '#15263D',
    secondary: '#36CFC9',
    bg: '#121417',
    surface: '#1C1F24',
    surface2: '#23272E',
    text: '#E6E9EE',
    muted: '#9AA3AF',
    border: '#2F353D',
    sidebarBg: '#0B0D10',
    sidebarText: '#AEB6C2',
    sidebarActiveBg: '#1F3A5F',
    success: '#5BB974',
    warning: '#E3A33B',
    danger: '#F07171',
    info: '#69A7F5',
    successSoft: '#16301F',
    warningSoft: '#33280F',
    dangerSoft: '#3A1A1A',
    infoSoft: '#152A44',
    chart: ['#4096FF', '#36CFC9', '#E3B341', '#B37FEB', '#73D13D'],
  },
  green: {
    ...classic,
    primary: '#2E7D32',
    primaryDark: '#1B5E20',
    primarySoft: '#E7F3E8',
    bg: '#F2F7F2',
    surface2: '#F7FBF7',
    text: '#1C2A1E',
    muted: '#5A6B5C',
    border: '#D8E5D9',
    sidebarBg: '#123A1A',
    sidebarText: '#C7DCC9',
    sidebarActiveBg: '#2E7D32',
    chart: ['#2E7D32', '#00838F', '#C99A2E', '#6D4C9F', '#8D6E63'],
  },
};

export const SWATCH: Record<ThemeId, string> = {
  classic: '#1F4E79',
  light: '#1677FF',
  dark: '#141414',
  green: '#2E7D32',
};

export const FONT_SANS =
  '"Inter", "Segoe UI", "Noto Sans", "Noto Sans Bengali", system-ui, sans-serif';
export const FONT_MONO = '"JetBrains Mono", Consolas, ui-monospace, monospace';

const kebab = (s: string) => s.replace(/[A-Z0-9]/g, (c) => `-${c.toLowerCase()}`);

/** CSS custom properties for a theme, named as in the mockup (`--color-primary`, `--chart-1`, ...). */
export function cssVariables(tokens: ThemeTokens): Record<string, string> {
  const vars: Record<string, string> = {};
  for (const [key, value] of Object.entries(tokens)) {
    if (key === 'chart') continue;
    vars[`--color-${kebab(key)}`] = value as string;
  }
  tokens.chart.forEach((c, i) => {
    vars[`--chart-${i + 1}`] = c;
  });
  vars['--color-on-primary'] = '#FFFFFF'; // text on primary / danger fills; white in all four themes (mockup)
  // Neutral overlays and shadows from the mockup CSS (same in every theme: they tint whatever is underneath).
  vars['--shade-soft'] = 'rgba(127, 127, 127, 0.12)';
  vars['--shade-faint'] = 'rgba(127, 127, 127, 0.1)';
  vars['--shade-line'] = 'rgba(127, 127, 127, 0.2)';
  vars['--on-primary-line'] = 'rgba(255, 255, 255, 0.4)';
  vars['--shadow-card'] = '0 1px 2px rgba(16, 24, 40, 0.06)';
  vars['--scrim'] = 'rgba(0, 0, 0, 0.35)';
  vars['--font-sans'] = FONT_SANS;
  vars['--font-mono'] = FONT_MONO;
  return vars;
}
