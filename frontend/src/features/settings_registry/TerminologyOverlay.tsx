import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useTerminology } from '@/api/settings';
import { applyTerminology } from './terminology';

/** Mounted once in the signed-in shell: merges the organization's wording into i18n, and again when it changes. */
export function TerminologyOverlay() {
  const { i18n } = useTranslation();
  const terms = useTerminology();
  useEffect(() => {
    applyTerminology(i18n, Array.isArray(terms.data) ? terms.data : []);
  }, [i18n, terms.data]);
  useEffect(() => () => applyTerminology(i18n, []), [i18n]);
  return null;
}
