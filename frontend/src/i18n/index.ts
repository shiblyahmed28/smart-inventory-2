import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import { PREF, readPref, writePref } from '@/prefs/storage';
import bnOrganizations from './bn/organizations.json';
import bnAccounts from './bn/accounts.json';
import bnRbac from './bn/rbac.json';
import bnAudit from './bn/audit.json';
import bnNotifications from './bn/notifications.json';
import bnSettings from './bn/settings.json';
import bnImports from './bn/imports.json';
import bnMasterdata from './bn/masterdata.json';
import bnWarehouses from './bn/warehouses.json';
import bnInventory from './bn/inventory.json';
import bnIdentification from './bn/identification.json';
import bnAnalytics from './bn/analytics.json';
import bnWorkflow from './bn/workflow.json';
import bnCommon from './bn/common.json';
import bnErrors from './bn/errors.json';
import bnMenu from './bn/menu.json';
import enOrganizations from './en/organizations.json';
import enAccounts from './en/accounts.json';
import enRbac from './en/rbac.json';
import enAudit from './en/audit.json';
import enNotifications from './en/notifications.json';
import enSettings from './en/settings.json';
import enImports from './en/imports.json';
import enMasterdata from './en/masterdata.json';
import enWarehouses from './en/warehouses.json';
import enInventory from './en/inventory.json';
import enIdentification from './en/identification.json';
import enAnalytics from './en/analytics.json';
import enWorkflow from './en/workflow.json';
import enCommon from './en/common.json';
import enErrors from './en/errors.json';
import enMenu from './en/menu.json';

export const LANGUAGES = ['en', 'bn'] as const;
export type Language = (typeof LANGUAGES)[number];
export const NAMESPACES = [
  'common',
  'menu',
  'errors',
  'organizations',
  'accounts',
  'rbac',
  'audit',
  'settings',
  'notifications',
  'masterdata',
  'imports',
  'warehouses',
  'inventory',
  'identification',
  'analytics',
  'workflow',
] as const;

function initialLanguage(): Language {
  const saved = readPref(PREF.language);
  return LANGUAGES.find((l) => l === saved) ?? 'en';
}

function syncDocument(language: string): void {
  document.documentElement.lang = language;
}

void i18n.use(initReactI18next).init({
  lng: initialLanguage(),
  fallbackLng: 'en',
  supportedLngs: [...LANGUAGES],
  ns: [...NAMESPACES],
  defaultNS: 'common',
  resources: {
    en: {
      common: enCommon,
      menu: enMenu,
      errors: enErrors,
      organizations: enOrganizations,
      accounts: enAccounts,
      rbac: enRbac,
      audit: enAudit,
      settings: enSettings,
      notifications: enNotifications,
      masterdata: enMasterdata,
      warehouses: enWarehouses,
      inventory: enInventory,
      identification: enIdentification,
      analytics: enAnalytics,
      workflow: enWorkflow,
      imports: enImports,
    },
    bn: {
      common: bnCommon,
      menu: bnMenu,
      errors: bnErrors,
      organizations: bnOrganizations,
      accounts: bnAccounts,
      rbac: bnRbac,
      audit: bnAudit,
      settings: bnSettings,
      notifications: bnNotifications,
      masterdata: bnMasterdata,
      warehouses: bnWarehouses,
      inventory: bnInventory,
      identification: bnIdentification,
      analytics: bnAnalytics,
      workflow: bnWorkflow,
      imports: bnImports,
    },
  },
  interpolation: { escapeValue: false },
  react: { bindI18nStore: 'added' }, // re-render when the organization's terminology is merged in
  returnNull: false,
});

syncDocument(i18n.language);
i18n.on('languageChanged', syncDocument);

export function setLanguage(language: Language): void {
  writePref(PREF.language, language);
  void i18n.changeLanguage(language);
}

export function currentLanguage(): Language {
  return i18n.language === 'bn' ? 'bn' : 'en';
}

export default i18n;
