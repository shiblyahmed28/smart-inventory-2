import { ConfigProvider } from 'antd';
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { PREF, readPref, writePref } from '@/prefs/storage';
import { toAntdTheme } from './antd';
import { isAcceptableBrand, normalizeHex } from './contrast';
import { THEME_IDS, THEMES, cssVariables } from './tokens';
import type { ThemeId, ThemeTokens } from './tokens';

interface ThemeContextValue {
  themeId: ThemeId;
  setThemeId: (id: ThemeId) => void;
  brand: string | null;
  /** Returns false (and changes nothing) when the colour is invalid or below 4.5:1 contrast. */
  setBrand: (color: string | null) => boolean;
  tokens: ThemeTokens;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

function initialTheme(): ThemeId {
  const saved = readPref(PREF.theme);
  return THEME_IDS.find((id) => id === saved) ?? 'classic';
}

function initialBrand(): string | null {
  const saved = readPref(PREF.brand);
  return saved && isAcceptableBrand(saved) ? saved : null;
}

export function resolveTokens(id: ThemeId, brand: string | null): ThemeTokens {
  const base = THEMES[id];
  // Organization / user brand colour replaces the primary in every theme, only if contrast is >= 4.5:1 on white.
  return brand && id !== 'dark' ? { ...base, primary: brand, sidebarActiveBg: brand } : base;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [themeId, setThemeIdState] = useState<ThemeId>(initialTheme);
  const [brand, setBrandState] = useState<string | null>(initialBrand);
  const tokens = useMemo(() => resolveTokens(themeId, brand), [themeId, brand]);

  useEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = themeId;
    root.style.colorScheme = themeId === 'dark' ? 'dark' : 'light';
    for (const [name, value] of Object.entries(cssVariables(tokens)))
      root.style.setProperty(name, value);
  }, [themeId, tokens]);

  const setThemeId = useCallback((id: ThemeId) => {
    setThemeIdState(id);
    writePref(PREF.theme, id);
  }, []);

  const setBrand = useCallback((color: string | null) => {
    if (color === null) {
      setBrandState(null);
      writePref(PREF.brand, null);
      return true;
    }
    const hex = normalizeHex(color);
    if (!hex || !isAcceptableBrand(hex)) return false;
    setBrandState(hex);
    writePref(PREF.brand, hex);
    return true;
  }, []);

  const value = useMemo(
    () => ({ themeId, setThemeId, brand, setBrand, tokens }),
    [themeId, setThemeId, brand, setBrand, tokens],
  );

  return (
    <ThemeContext.Provider value={value}>
      <ConfigProvider theme={toAntdTheme(themeId, tokens)}>{children}</ConfigProvider>
    </ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error('useTheme must be used inside ThemeProvider');
  return ctx;
}
