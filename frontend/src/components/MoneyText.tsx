import { useTranslation } from 'react-i18next';
import { formatMoney, formatQty } from '@/i18n/decimal';

/** Money in taka: ৳, Bangladeshi grouping, Bangla digits in Bangla mode. A null value (not allowed to see it, or
 * none) shows as a dash. */
export function MoneyText({ value }: { value: string | null | undefined }) {
  const { i18n } = useTranslation();
  return <span className="num">{value == null ? '—' : formatMoney(value, i18n.language)}</span>;
}

/** A stock quantity with the same grouping and digits. */
export function QtyText({ value, uom }: { value: string; uom?: string }) {
  const { i18n } = useTranslation();
  return <span className="num">{formatQty(value, i18n.language, uom)}</span>;
}
