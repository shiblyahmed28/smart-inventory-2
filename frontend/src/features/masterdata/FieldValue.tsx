import { useTranslation } from 'react-i18next';
import { localLabel } from '@/api/masterdata';
import type { CustomField } from '@/api/masterdata';
import { localizeDigits } from '@/i18n/digits';
import { RecordName } from './RecordName';

const REF_RESOURCE: Record<string, string> = {
  ITEM: 'items',
  CATEGORY: 'categories',
  BRAND: 'brands',
  MANUFACTURER: 'manufacturers',
};

/** A stored custom field value, shown for reading: choices by label, references by name, yes/no, localized digits. */
export function FieldValue({ field, value }: { field: CustomField; value: unknown }) {
  const { t, i18n } = useTranslation('masterdata');
  if (value === undefined || value === null || value === '') return <>—</>;
  const label = (v: unknown) => {
    const choice = field.choices.find((c) => c.value === v);
    return choice ? localLabel(choice, i18n.language) : String(v);
  };
  switch (field.data_type) {
    case 'BOOL':
      return <>{value ? t('yes', { ns: 'common' }) : t('no', { ns: 'common' })}</>;
    case 'CHOICE':
      return <>{label(value)}</>;
    case 'MULTI':
      return <>{(value as unknown[]).map(label).join(', ')}</>;
    case 'NUMBER':
    case 'DATE':
      return <>{localizeDigits(String(value), i18n.language)}</>;
    case 'REF':
      return REF_RESOURCE[field.ref_entity] ? (
        <RecordName resource={REF_RESOURCE[field.ref_entity]!} id={String(value)} />
      ) : (
        <>{String(value)}</>
      );
    default:
      return <>{String(value)}</>;
  }
}
