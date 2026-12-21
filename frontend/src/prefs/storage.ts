// Preferences (theme, language, brand colour) are cached in localStorage so the first paint is right; /me/preferences/
// is the source of truth and follows the user (see PreferencesSync). Storage can be blocked or full, so every access is guarded.
export function readPref(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writePref(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    /* blocked or full: the preference simply is not remembered */
  }
}

export const PREF = {
  theme: 'si-theme',
  language: 'si-lang',
  brand: 'si-brand',
  organization: 'si-org',
  synced: 'si-prefs-synced',
  density: 'si-density',
} as const;
