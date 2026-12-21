import type { TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useCursorList } from '@/api/cursor';
import type { CursorParams } from '@/api/cursor';
import type { Movement } from '@/api/inventory';
import { useDimensions } from '@/api/pools';
import { CursorTable } from '@/components/CursorTable';
import { formatDateTime } from '@/components/datetime';
import { MoneyText } from '@/components/MoneyText';
import { formatDelta, itemName, TxnLink } from './common';

/** Columns of a movement, shared by the ledger viewer and a transaction's Movements tab. */
export function useMovementColumns(hidden: string[] = []): TableColumnsType<Movement> {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const dims = useDimensions();
  const columns: TableColumnsType<Movement> = [
    {
      title: t('columns.posted'),
      key: 'posted',
      render: (_, r) => formatDateTime(r.posted_at, lang),
    },
    {
      title: t('columns.number'),
      key: 'number',
      render: (_, r) => <TxnLink id={r.txn} number={r.number} />,
    },
    { title: t('columns.type'), key: 'type', render: (_, r) => t(`txnTypes.${r.txn_type}`) },
    {
      title: t('columns.item'),
      key: 'item',
      render: (_, r) => (
        <>
          <span className="mono">{r.item_code}</span> {itemName(r, lang)}
          {r.oid && (
            <>
              {' · '}
              <Link className="mono" to={`/stock/units/${r.unit}`}>
                {r.oid}
              </Link>
            </>
          )}
        </>
      ),
    },
    {
      title: t('columns.place'),
      key: 'place',
      render: (_, r) => <span className="mono">{`${r.warehouse_code} / ${r.location_code}`}</span>,
    },
    { title: t('columns.lot'), key: 'lot', render: (_, r) => r.lot_no ?? '—' },
    {
      title: t('columns.status'),
      key: 'status',
      render: (_, r) => t(`statuses.${r.status_code}`, r.status_code),
    },
    { title: t('columns.pool'), key: 'pool', render: (_, r) => r.pool_code },
    { title: t('columns.grade'), key: 'grade', render: (_, r) => r.grade_code },
    {
      title: t('columns.qty'),
      key: 'qty',
      align: 'right',
      render: (_, r) => (
        <span className="num">{`${formatDelta(r.qty_delta, lang, r.uom_code)} ${r.uom_code}`}</span>
      ),
    },
    {
      title: t('columns.value'),
      key: 'value',
      align: 'right',
      render: (_, r) => <MoneyText value={r.value_delta} />,
    },
    { title: t('columns.by'), key: 'by', render: (_, r) => r.posted_by_name ?? '—' },
  ];
  const skip = [
    ...hidden,
    ...(dims.showPool ? [] : ['pool']),
    ...(dims.showGrade ? [] : ['grade']),
  ];
  return columns.filter((c) => !skip.includes(String(c.key)));
}

export function MovementList({ params, hidden }: { params: CursorParams; hidden?: string[] }) {
  const { t } = useTranslation('inventory');
  const list = useCursorList<Movement>('movements', '/api/v1/movements/', params);
  const columns = useMovementColumns(hidden);
  return (
    <CursorTable<Movement>
      caption={t('ledger.title')}
      list={list}
      columns={columns}
      emptyTitle={t('ledger.empty')}
      emptyText={t('ledger.emptyText')}
    />
  );
}
