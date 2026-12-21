import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import { updatePreferences } from '@/api/accounts';
import { useMe } from '@/api/me';
import type { Me, MePreferences } from '@/api/me';
import { useActiveOrganizationId } from '@/api/organization';
import { setLanguage } from '@/i18n';
import i18n from '@/i18n';
import { applyDensity } from '@/prefs/density';
import { PREF, readPref, writePref } from '@/prefs/storage';
import { normalizeHex } from '@/theme/contrast';
import { useTheme } from '@/theme/ThemeProvider';
import { THEME_IDS } from '@/theme/tokens';

/**
 * Keeps this browser and the server in step (renders nothing):
 *  - first sign-in of a user on this browser: what the browser already has (theme, language, colour) is sent to the
 *    server, so choices made before 1.5 are not lost;
 *  - later: the server's values win, so preferences follow the user to another browser;
 *  - every change made here is saved to the server.
 */
export function PreferencesSync() {
  const me = useMe();
  const org = useActiveOrganizationId();
  const client = useQueryClient();
  const { themeId, setThemeId, brand, setBrand } = useTheme();
  const applied = useRef<string | null>(null);
  const save = useMutation({
    mutationFn: updatePreferences,
    meta: { silent: true },
    onSuccess: (prefs) =>
      client.setQueryData<Me>(['me', org], (old) => (old ? { ...old, preferences: prefs } : old)),
  });
  const userId = me.data?.id;
  const server = me.data?.preferences;

  // 1. adopt (or migrate) once per user and browser session
  useEffect(() => {
    if (!userId || !server || applied.current === userId) return;
    applied.current = userId;
    const flag = `${PREF.synced}:${userId}`;
    const first = readPref(flag) === null;
    if (first) writePref(flag, '1');
    // First sign-in of this user here: what this browser already stores wins (and goes up to the server); anything
    // it does not store (a brand-new browser) is taken from the server. Later sign-ins: the server wins.
    const localLanguage = readPref(PREF.language);
    const merged: MePreferences = first
      ? {
          ...server,
          theme: THEME_IDS.find((id) => id === readPref(PREF.theme)) ?? server.theme,
          language:
            localLanguage === 'bn' || localLanguage === 'en' ? localLanguage : server.language,
          primary_color: normalizeHex(readPref(PREF.brand) ?? '') ?? server.primary_color,
        }
      : server;
    if (first) {
      const changes: Partial<MePreferences> = {};
      if (merged.theme !== server.theme) changes.theme = merged.theme;
      if (merged.language !== server.language) changes.language = merged.language;
      if (merged.primary_color !== server.primary_color)
        changes.primary_color = merged.primary_color;
      if (Object.keys(changes).length) save.mutate(changes);
    }
    setThemeId(merged.theme);
    if (merged.language !== i18n.language) setLanguage(merged.language);
    setBrand(merged.primary_color || null);
    applyDensity(merged.density);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userId, server]);

  // 2. save what the user changes here
  useEffect(() => {
    if (!server || applied.current !== userId) return;
    const changes: Partial<MePreferences> = {};
    if (themeId !== server.theme) changes.theme = themeId;
    const language = i18n.language === 'bn' ? 'bn' : 'en';
    if (language !== server.language) changes.language = language;
    if (
      (brand ?? '') !== (server.primary_color ?? '').toUpperCase() &&
      (brand ?? '') !== server.primary_color
    )
      changes.primary_color = brand ?? '';
    if (Object.keys(changes).length && !save.isPending) save.mutate(changes);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [themeId, brand, i18n.language, server]);

  return null;
}
