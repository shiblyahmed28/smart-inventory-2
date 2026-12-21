import { Button, Select, Table } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useInTransit } from '@/api/transfers';
import type { InTransitRow } from '@/api/transfers';
import { formatDateTime } from '@/components/datetime';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { formatQty } from '@/i18n/decimal';
import { localizeDigits, formatDocNo } from '@/i18n/digits';
import { itemName } from '../common';
import { ageDays } from './common';

/** Everything on the road, oldest first, by the warehouse it goes to. */
export default function InTransitPage() {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const rows = useInTransit();
  const [warehouse, setWarehouse] = useState<string>();
  const all = rows.data ?? [];
  const shown = all
    .filter((r) => !warehouse || r.destination_warehouse_code === warehouse)
    .sort((a, b) => a.dispatched_at.localeCompare(b.dispatched_at));
  const columns: TableColumnsType<InTransitRow> = [
    {
      title: t('columns.number'),
      key: 'number',
      render: (_, r) => (
        <Link className="mono" to={`/transfers/${r.transfer}`}>
          {formatDocNo(r.number)}
        </Link>
      ),
    },
    {
      title: t('columns.item'),
      key: 'item',
      render: (_, r) => (
        <>
          <span className="mono">{r.item_code}</span> {itemName(r, lang)}
        </>
      ),
    },
    {
      title: t('columns.qty'),
      key: 'qty',
      align: 'right',
      render: (_, r) => formatQty(r.qty, lang, r.uom_code),
    },
    { title: t('transfer.source'), key: 'from', dataIndex: 'source_warehouse_code' },
    { title: t('transfer.destination'), key: 'to', dataIndex: 'destination_warehouse_code' },
    {
      title: t('transfer.left'),
      key: 'left',
      render: (_, r) => formatDateTime(r.dispatched_at, lang),
    },
    {
      title: t('transfer.age'),
      key: 'age',
      align: 'right',
      render: (_, r) => localizeDigits(ageDays(r.dispatched_at), lang),
    },
  ];

  return (
    <>
      <PageHead
        title={t('transfer.inTransit')}
        note={t('transfer.inTransitNote')}
        actions={
          <Link to="/transfers">
            <Button>{t('transfer.title')}</Button>
          </Link>
        }
      />
      <div className="card stack">
        {rows.isLoading ? (
          <LoadingState />
        ) : rows.isError ? (
          <ErrorState title={t('transfer.loadError')} onRetry={() => void rows.refetch()} />
        ) : all.length === 0 ? (
          <EmptyState title={t('transfer.nothingOnRoad')} />
        ) : (
          <>
            <Select
              aria-label={t('transfer.destination')}
              placeholder={t('transfer.destination')}
              allowClear
              style={{ maxWidth: 280 }}
              value={warehouse}
              onChange={setWarehouse}
              options={[...new Set(all.map((r) => r.destination_warehouse_code))]
                .sort()
                .map((v) => ({ value: v, label: v }))}
            />
            <Table<InTransitRow>
              aria-label={t('transfer.inTransit')}
              size="small"
              rowKey={(r) => `${r.transfer}:${r.item}:${r.qty}`}
              columns={columns}
              dataSource={shown}
              pagination={{ pageSize: 25, hideOnSinglePage: true }}
              scroll={{ x: 'max-content' }}
            />
          </>
        )}
      </div>
    </>
  );
}
export { InTransitPage as Component };
