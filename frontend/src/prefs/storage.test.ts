import { PREF, readPref, writePref } from './storage';

describe('preferences storage', () => {
  it('round-trips a value', () => {
    writePref(PREF.theme, 'dark');
    expect(readPref(PREF.theme)).toBe('dark');
    writePref(PREF.theme, null);
    expect(readPref(PREF.theme)).toBeNull();
  });

  it('never throws when storage is blocked', () => {
    const spy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError');
    });
    expect(readPref(PREF.theme)).toBeNull();
    expect(() => writePref(PREF.theme, 'dark')).not.toThrow();
    spy.mockRestore();
    set.mockRestore();
  });
});
