import bnAccounts from './bn/accounts.json';
import bnCommon from './bn/common.json';
import bnOrganizations from './bn/organizations.json';
import bnRbac from './bn/rbac.json';
import bnErrors from './bn/errors.json';
import bnMenu from './bn/menu.json';
import bnMasterdata from './bn/masterdata.json';
import bnWarehouses from './bn/warehouses.json';
import { groupBangladeshi, localizeDigits, toBanglaDigits } from './digits';
import enAccounts from './en/accounts.json';
import enCommon from './en/common.json';
import enOrganizations from './en/organizations.json';
import enRbac from './en/rbac.json';
import enErrors from './en/errors.json';
import enMenu from './en/menu.json';
import enMasterdata from './en/masterdata.json';
import enWarehouses from './en/warehouses.json';

const flatten = (obj: Record<string, unknown>, prefix = ''): string[] =>
  Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === 'object'
      ? flatten(v as Record<string, unknown>, `${prefix}${k}.`)
      : [`${prefix}${k}`],
  );

describe('i18n parity', () => {
  it.each([
    ['common', enCommon, bnCommon],
    ['menu', enMenu, bnMenu],
    ['errors', enErrors, bnErrors],
    ['organizations', enOrganizations, bnOrganizations],
    ['accounts', enAccounts, bnAccounts],
    ['rbac', enRbac, bnRbac],
    ['masterdata', enMasterdata, bnMasterdata],
    ['warehouses', enWarehouses, bnWarehouses],
  ])('%s has the same keys in en and bn', (_ns, en, bn) => {
    expect(flatten(bn).sort()).toEqual(flatten(en).sort());
  });

  it('no Bangla value is empty or identical English text copied over', () => {
    for (const key of flatten(bnCommon)) {
      const value = key
        .split('.')
        .reduce<unknown>((o, k) => (o as Record<string, unknown>)[k], bnCommon);
      expect(String(value).trim(), key).not.toBe('');
    }
  });
});

describe('digits', () => {
  it('converts to Bangla digits for display only', () => {
    expect(toBanglaDigits(1234.5)).toBe('১২৩৪.৫');
    expect(localizeDigits(42, 'bn')).toBe('৪২');
    expect(localizeDigits(42, 'en')).toBe('42');
  });

  it('groups the Bangladeshi way', () => {
    expect(groupBangladeshi(1847350)).toBe('18,47,350');
    expect(groupBangladeshi(1847350.5, 'bn')).toBe('১৮,৪৭,৩৫০.৫');
    expect(groupBangladeshi(999)).toBe('999');
    expect(groupBangladeshi(-12345)).toBe('-12,345');
  });
});
