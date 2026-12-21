import { useSyncExternalStore } from 'react';
import { PREF, readPref, writePref } from '@/prefs/storage';
import { setOrganizationProvider } from './client';

/**
 * The organization the user is working in. Sent as `X-Organization-Id` on every call and remembered in this browser;
 * the server decides what the user may see there (a wrong id is a 403), so this is convenience, not security.
 */
let active: string | null = readPref(PREF.organization);
const listeners = new Set<() => void>();

setOrganizationProvider(() => active);

export function getActiveOrganizationId(): string | null {
  return active;
}

export function setActiveOrganizationId(id: string | null): void {
  if (id === active) return;
  active = id;
  writePref(PREF.organization, id);
  listeners.forEach((l) => l());
}

export function useActiveOrganizationId(): string | null {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => active,
  );
}

/** Test helper: forget the in-memory choice. */
export function resetActiveOrganization(): void {
  active = readPref(PREF.organization);
}
