import { useState } from 'react';
import type { Key } from 'react';
import { PrintLabelsButton } from '@/features/identification/PrintLabelsButton';
import { useCan } from '@/auth/useCan';
import { Button } from 'antd';
import type { TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { Lot } from '@/api/inventory';
import { usePagedList } from '@/api/paged';
import { DataTable } from '@/components/DataTable';
import { FilterBar } from '@/components/FilterBar';
import { PageHead } from '@/components/PageHead';
import { useListState } from '@/components/useListState';
import { formatDay, itemName, StockNav } from './common';
import { DateFilter } from './filters';

type LotFilters = { expiry_from?: string; expiry_to?: string };

export default function LotsPage() {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const list = useListState<LotFilters>({});
  const can = useCan();
  const [picked, setPicked] = useState<Key[]>([]);
  const rows = usePagedList<Lot>('lots', '/api/v1/lots/', list.params);
  const columns: TableColumnsType<Lot> = [
    {
      title: t('columns.lot'),
      dataIndex: 'lot_no',
      key: 'lot_no',
      sorter: true,
      render: (v: string) => <span className="mono">{v}</span>,
    },
    {
      title: t('columns.item'),
      key: 'item',
      render: (_, r) => (
        <Link to={`/items/${r.item}?tab=stock`}>
          <span className="mono">{r.item_code}</span> {itemName(r, lang)}
        </Link>
      ),
    },
    { title: t('lots.made'), key: 'mfg', render: (_, r) => formatDay(r.mfg_date, lang) },
    {
      title: t('lots.expiry'),
      key: 'expiry_date',
      sorter: true,
      render: (_, r) => formatDay(r.expiry_date, lang),
    },
    {
      title: '',
      key: 'open',
      render: (_, r) => (
        <Link to={`/stock/ledger?lot=${r.id}`}>
          <Button size="small">{t('lots.movements')}</Button>
        </Link>
      ),
    },
  ];
  return (
    <>
      <PageHead
        title={t('lots.title')}
        note={t('lots.note')}
        actions={
          picked.length > 0 && (
            <PrintLabelsButton
              showCount
              targets={picked.map((id) => ({ type: 'LOT', id: String(id) }))}
            />
          )
        }
      />
      <StockNav />
      <div className="card">
        <FilterBar
          search={list.search}
          onSearch={list.setSearch}
          onReset={list.reset}
          searchLabel={t('lots.search')}
        >
          <DateFilter
            label={t('stock.expiryFrom')}
            value={list.filters.expiry_from}
            onChange={(v) => list.setFilter('expiry_from', v)}
          />
          <DateFilter
            label={t('stock.expiryTo')}
            value={list.filters.expiry_to}
            onChange={(v) => list.setFilter('expiry_to', v)}
          />
        </FilterBar>
        <DataTable<Lot>
          caption={t('lots.title')}
          selection={
            can('identification.label.print') ? { keys: picked, onChange: setPicked } : undefined
          }
          columns={columns}
          rows={rows.data?.results}
          rowKey={(r) => r.id}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isLoading || rows.isPlaceholderData}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t('lots.empty')}
          emptyText={t('lots.emptyText')}
        />
      </div>
    </>
  );
}
export { LotsPage as Component };
