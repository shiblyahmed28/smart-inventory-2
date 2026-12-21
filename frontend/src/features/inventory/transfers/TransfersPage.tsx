import { formatDocNo } from '@/i18n/digits';
import { Button, Input, Select, Space, Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';
import { TRANSFER_STATES, useTransfers } from '@/api/transfers';
import type { TransferRow } from '@/api/transfers';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { formatDateTime } from '@/components/datetime';
import { ExportButton } from '@/components/ExportButton';
import { PageHead } from '@/components/PageHead';
import { useDebounced } from '@/components/useDebounced';
import { useListState } from '@/components/useListState';
import { WarehousePicker } from '@/components/WarehousePicker';
import { STATE_COLORS } from './common';

export default function TransfersPage() {
  const { t, i18n } = useTranslation('inventory');
  const can = useCan();
  const navigate = useNavigate();
  const list = useListState<{
    state?: string;
    source_warehouse?: string;
    destination_warehouse?: string;
  }>({});
  const search = useDebounced(list.search.trim());
  const rows = useTransfers({ ...list.params, search });

  const columns: TableColumnsType<TransferRow> = [
    {
      title: t('columns.number'),
      key: 'number',
      render: (_, r) => (
        <Link className="mono" to={`/transfers/${r.id}`}>
          {formatDocNo(r.number)}
        </Link>
      ),
    },
    {
      title: t('doc.date'),
      key: 'date',
      render: (_, r) => formatDateTime(r.dispatched_at ?? r.created_at, i18n.language),
    },
    { title: t('transfer.source'), key: 'from', dataIndex: 'source_warehouse_code' },
    { title: t('transfer.destination'), key: 'to', dataIndex: 'destination_warehouse_code' },
    { title: t('doc.reference'), key: 'reference', dataIndex: 'reference_no' },
    {
      title: t('columns.status'),
      key: 'state',
      render: (_, r) => <Tag color={STATE_COLORS[r.state]}>{t(`transfer.states.${r.state}`)}</Tag>,
    },
  ];
  const warehouseFilter = (key: 'source_warehouse' | 'destination_warehouse', label: string) => (
    <WarehousePicker
      placeholder={label}
      activeOnly={false}
      value={list.filters[key] ?? null}
      onChange={(id: string | null) => list.setFilter(key, id ?? undefined)}
    />
  );

  return (
    <>
      <PageHead
        title={t('transfer.title')}
        note={t('transfer.note')}
        actions={
          <Space wrap>
            <ExportButton
              report="transfers"
              filters={{}}
              blocked={
                search ||
                list.filters.state ||
                list.filters.source_warehouse ||
                list.filters.destination_warehouse
                  ? t('report.blockedFilters', { ns: 'analytics' })
                  : undefined
              }
            />
            <Link to="/transfers/in-transit">
              <Button>{t('transfer.inTransit')}</Button>
            </Link>
            {can('inventory.transfer.create') && (
              <Button type="primary" onClick={() => navigate('/transfers/new')}>
                {t('transfer.new')}
              </Button>
            )}
          </Space>
        }
      />
      <div className="card stack">
        <div className="import-options doc-head">
          <Input
            aria-label={t('transfer.search')}
            placeholder={t('transfer.search')}
            value={list.search}
            onChange={(e) => list.setSearch(e.target.value)}
          />
          {warehouseFilter('source_warehouse', t('transfer.source'))}
          {warehouseFilter('destination_warehouse', t('transfer.destination'))}
          <Select
            aria-label={t('columns.status')}
            placeholder={t('columns.status')}
            allowClear
            value={list.filters.state}
            onChange={(v: string | undefined) => list.setFilter('state', v)}
            options={TRANSFER_STATES.map((v) => ({ value: v, label: t(`transfer.states.${v}`) }))}
          />
        </div>
        <DataTable<TransferRow>
          caption={t('transfer.title')}
          rowKey={(r) => r.id}
          columns={columns}
          rows={rows.data?.results}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isFetching}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t('transfer.empty')}
          emptyText={t('transfer.emptyText')}
        />
      </div>
    </>
  );
}
export { TransfersPage as Component };
