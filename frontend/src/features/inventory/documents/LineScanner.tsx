import { useLayoutEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError } from '@/api/errors';
import { resolveScan } from '@/api/scan';
import type { DocKind } from '@/api/documents';
import { ScanInput } from '@/components/scan/ScanInput';
import type { ScanMethod, ScanOutcome } from '@/components/scan/ScanInput';
import { formatQty } from '@/i18n/decimal';
import type { Line } from './lines';
import { applyScan } from './scanning';

/** The scan box above the lines of a document or transfer form. */
export function LineScanner({
  kind,
  warehouse,
  lines,
  onLines,
}: {
  kind: DocKind;
  warehouse: string | null;
  lines: Line[];
  onLines: (next: Line[]) => void;
}) {
  const { t, i18n } = useTranslation('identification');
  const lang = i18n.language;
  // the answer of an earlier scan may arrive before the form has drawn it
  const latest = useRef(lines);
  useLayoutEffect(() => {
    latest.current = lines;
  }, [lines]);

  const scan = async (value: string, method: ScanMethod): Promise<ScanOutcome> => {
    if (!warehouse) return { ok: false, text: t('scan.chooseWarehouse') };
    try {
      const found = await resolveScan(value);
      const name =
        found.target_type === 'LOCATION'
          ? found.location_code
          : found.oid ||
            `${found.item_code} ${(lang === 'bn' && found.item_name_bn) || found.item_name_en}`;
      const applied = applyScan(latest.current, found, method, value, kind, warehouse, name);
      if (applied.ok) {
        latest.current = applied.lines;
        onLines(applied.lines);
      }
      const qty = applied.qty ? formatQty(applied.qty, lang) : '';
      return { ok: applied.ok, text: t(`scan.${applied.message}`, { name, qty }) };
    } catch (error) {
      const unknown = error instanceof ApiError && error.status === 404;
      return { ok: false, text: t(unknown ? 'scan.notFound' : 'scan.failed', { value }) };
    }
  };

  return <ScanInput label={t('scan.box')} onScan={scan} />;
}
