import { PREF, readPref, writePref } from './storage';

export type Density = 'comfortable' | 'compact';

/** Remembers the density and exposes it as `data-density` on <html> for CSS. */
export function applyDensity(density: Density): void {
  writePref(PREF.density, density);
  document.documentElement.dataset.density = density;
}

export const savedDensity = (): Density =>
  readPref(PREF.density) === 'compact' ? 'compact' : 'comfortable';
