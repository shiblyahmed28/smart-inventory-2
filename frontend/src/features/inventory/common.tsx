import { useTranslation } from 'react-i18next';
import { Link, NavLink } from 'react-router';
import { formatQty } from '@/i18n/decimal';
import { localizeDigits, formatDocNo } from '@/i18n/digits';

export const itemName = (
  row: { item_name_en: string; item_name_bn: string },
  language: string,
): string => (language === 'bn' && row.item_name_bn) || row.item_name_en;

/** A calendar date (`YYYY-MM-DD`) in the reader's digits. */
export const formatDay = (value: string | null, language: string): string =>
  value ? localizeDigits(value.split('-').reverse().join('/'), language) : '—';

/** A movement quantity with its sign: +5 came in, -5 went out. */
export const formatDelta = (value: string, language: string, uom?: string): string =>
  `${value.startsWith('-') ? '' : '+'}${formatQty(value, language, uom)}`;

export function TxnLink({ id, number }: { id: string; number: string }) {
  return (
    <Link className="mono" to={`/stock/transactions/${id}`}>
      {formatDocNo(number)}
    </Link>
  );
}

/** The three list screens of the stock area. */
export function StockNav() {
  const { t } = useTranslation('inventory');
  return (
    <nav className="sub-nav" aria-label={t('nav.label')}>
      <NavLink to="/stock" end>
        {t('nav.stock')}
      </NavLink>
      <NavLink to="/stock/ledger">{t('nav.ledger')}</NavLink>
      <NavLink to="/stock/lots">{t('nav.lots')}</NavLink>
    </nav>
  );
}
