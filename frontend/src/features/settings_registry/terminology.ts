import type { i18n as I18n } from 'i18next';
import type { Term } from '@/api/settings';
import { LANGUAGES } from '@/i18n';

// What each overridden label said before we changed it, so another organization (or a removed override) gets it back.
const originals = new Map<string, { lng: string; ns: string; path: string; value: string }>();

/** Replaces the product's wording with the organization's. Only labels that already exist can be replaced. */
export function applyTerminology(i18n: I18n, terms: Term[]): void {
  for (const { lng, ns, path, value } of originals.values()) i18n.addResource(lng, ns, path, value);
  originals.clear();
  for (const term of terms) {
    const colon = term.key.indexOf(':');
    const ns = colon > 0 ? term.key.slice(0, colon) : 'common';
    const path = term.key.slice(colon + 1);
    for (const lng of LANGUAGES) {
      const text = lng === 'bn' ? term.text_bn : term.text_en;
      const value: unknown = i18n.getResource(lng, ns, path);
      if (!text || typeof value !== 'string') continue;
      originals.set(`${lng}|${ns}|${path}`, { lng, ns, path, value });
      i18n.addResource(lng, ns, path, text);
    }
  }
}

/** Menu labels offered in the key picker; any other existing label can be typed as `namespace:path`. */
export function labelKeys(i18n: I18n): { value: string; label: string }[] {
  const items = (i18n.getResource(i18n.language, 'menu', 'item') ?? {}) as Record<string, string>;
  return Object.entries(items).map(([key, text]) => ({
    value: `menu:item.${key}`,
    label: `menu:item.${key} — ${text}`,
  }));
}
