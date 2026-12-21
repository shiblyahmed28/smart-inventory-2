import { useTranslation } from 'react-i18next';
import { localName, useRecord } from '@/api/masterdata';

/** The name of a master record shown by id (category, brand, unit, ...). Looked up once per id and cached. */
export function RecordName({
  resource,
  id,
  showCode = false,
}: {
  resource: string;
  id: string | null | undefined;
  showCode?: boolean;
}) {
  const { i18n } = useTranslation();
  const row = useRecord<{ code: string; name_en: string; name_bn: string }>(resource, id);
  if (!id) return <>—</>;
  if (!row.data) return <span className="muted">…</span>;
  return (
    <>
      {showCode && <span className="mono">{row.data.code} · </span>}
      {localName(row.data, i18n.language)}
    </>
  );
}
