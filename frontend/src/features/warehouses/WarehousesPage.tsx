import { Button, Select } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { localName } from '@/api/masterdata';
import { usePagedList } from '@/api/paged';
import { OPERATIONAL_STATUSES, WAREHOUSE_TYPES } from '@/api/warehouses';
import type { Warehouse } from '@/api/warehouses';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { FilterBar } from '@/components/FilterBar';
import { PageHead } from '@/components/PageHead';
import { useListState } from '@/components/useListState';
import { localizeDigits } from '@/i18n/digits';
import { StatusChip } from './StatusChip';
import { WarehouseForm } from './WarehouseForm';

/** The warehouses the signed-in person reaches. A warehouse outside their scope is not in the list and its address
 * answers "not found" (the server decides; this page only shows what it is given). */
export default function WarehousesPage() {
  const { t, i18n } = useTranslation('warehouses');
  const navigate = useNavigate();
  const can = useCan();
  const canCreate = can('warehouses.warehouse.create');
  const list = useListState<{ status?: string; warehouse_type?: string }>({});
  const rows = usePagedList<Warehouse>('warehouses', '/api/v1/warehouses/', list.params);
  const [creating, setCreating] = useState(false);

  const columns: TableColumnsType<Warehouse> = [
    {
      title: t('columns.code'),
      dataIndex: 'code',
      key: 'code',
      sorter: true,
      render: (code: string) => <span className="mono">{code}</span>,
    },
    {
      title: t('columns.name'),
      key: 'name_en',
      sorter: true,
      render: (_, r) => localName(r, i18n.language),
    },
    {
      title: t('columns.type'),
      key: 'warehouse_type',
      render: (_, r) => t(`types.${r.warehouse_type}`),
    },
    {
      title: t('columns.unit'),
      key: 'org_unit',
      render: (_, r) => (r.org_unit_code ? <span className="mono">{r.org_unit_code}</span> : '—'),
    },
    {
      title: t('columns.locations'),
      key: 'location_count',
      align: 'right',
      render: (_, r) => localizeDigits(r.location_count, i18n.language),
    },
    {
      title: t('columns.status'),
      key: 'status',
      render: (_, r) => <StatusChip status={r.status} />,
    },
    {
      title: '',
      key: 'open',
      render: (_, r) => (
        <Button size="small" onClick={() => navigate(`/warehouses/${r.id}`)}>
          {t('open')}
        </Button>
      ),
    },
  ];

  return (
    <>
      <PageHead
        title={t('title')}
        note={t('note')}
        actions={
          <>
            {can('warehouses.warehouse.view') && (
              <Button onClick={() => navigate('/warehouses/levels')}>{t('levels.link')}</Button>
            )}
            {canCreate && (
              <Button type="primary" onClick={() => setCreating(true)}>
                {t('new')}
              </Button>
            )}
          </>
        }
      />
      <div className="card">
        <FilterBar
          search={list.search}
          onSearch={list.setSearch}
          onReset={list.reset}
          searchLabel={t('searchPlaceholder')}
        >
          <Select
            allowClear
            placeholder={t('columns.status')}
            aria-label={t('columns.status')}
            value={list.filters.status}
            onChange={(v) => list.setFilter('status', v)}
            style={{ minWidth: 150 }}
            options={OPERATIONAL_STATUSES.map((v) => ({ value: v, label: t(`status.${v}`) }))}
          />
          <Select
            allowClear
            placeholder={t('columns.type')}
            aria-label={t('columns.type')}
            value={list.filters.warehouse_type}
            onChange={(v) => list.setFilter('warehouse_type', v)}
            style={{ minWidth: 170 }}
            options={WAREHOUSE_TYPES.map((v) => ({ value: v, label: t(`types.${v}`) }))}
          />
        </FilterBar>
        <DataTable<Warehouse>
          caption={t('title')}
          rowKey={(r) => r.id}
          columns={columns}
          rows={rows.data?.results}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isLoading || rows.isFetching}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t('emptyTitle')}
          emptyText={canCreate ? t('emptyText') : t('emptyScope')}
          onRowClick={(r) => navigate(`/warehouses/${r.id}`)}
        />
      </div>
      {creating && (
        <WarehouseForm
          onClose={() => setCreating(false)}
          onSaved={(w) => navigate(`/warehouses/${w.id}`)}
        />
      )}
    </>
  );
}
export { WarehousesPage as Component };
