import { App as AntApp, Button, Select, Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { REORDER_STATES, useAcknowledge, useReorderEvents } from '@/api/reorder';
import type { ReorderEvent, ReorderState } from '@/api/reorder';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { formatDateTime } from '@/components/datetime';
import { ExportButton } from '@/components/ExportButton';
import { PageHead } from '@/components/PageHead';
import { useListState } from '@/components/useListState';
import { WarehousePicker } from '@/components/WarehousePicker';
import { formatQty } from '@/i18n/decimal';
import { itemName } from './common';
import { failureOf } from './documents/DocumentForm';

const COLORS: Record<ReorderState, string> = {
  OPEN: 'warning',
  ACKNOWLEDGED: 'processing',
  RESOLVED: 'success',
};

export default function ReorderPage() {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const can = useCan();
  const { message } = AntApp.useApp();
  const list = useListState<{ state?: string; warehouse?: string }>({});
  const rows = useReorderEvents(list.params);
  const acknowledge = useAcknowledge();

  const columns: TableColumnsType<ReorderEvent> = [
    {
      title: t('columns.item'),
      key: 'item',
      render: (_, r) => (
        <Link to={`/items/${r.item}`}>
          <span className="mono">{r.item_code}</span> {itemName(r, lang)}
        </Link>
      ),
    },
    { title: t('columns.warehouse'), key: 'warehouse', dataIndex: 'warehouse_code' },
    {
      title: t('reorder.available'),
      key: 'available',
      align: 'right',
      render: (_, r) => `${formatQty(r.available_at_trigger, lang, r.uom_code)} ${r.uom_code}`,
    },
    {
      title: t('reorder.point'),
      key: 'point',
      align: 'right',
      render: (_, r) => formatQty(r.reorder_point, lang, r.uom_code),
    },
    {
      title: t('reorder.quantity'),
      key: 'quantity',
      align: 'right',
      render: (_, r) => (r.reorder_qty ? formatQty(r.reorder_qty, lang, r.uom_code) : '—'),
    },
    {
      title: t('reorder.since'),
      key: 'since',
      render: (_, r) => formatDateTime(r.created_at, lang),
    },
    {
      title: t('columns.status'),
      key: 'state',
      render: (_, r) => (
        <>
          <Tag color={COLORS[r.state]}>{t(`reorder.states.${r.state}`)}</Tag>
          {r.acknowledged_by_name && <span className="muted">{r.acknowledged_by_name}</span>}
        </>
      ),
    },
    {
      title: '',
      key: 'action',
      render: (_, r) =>
        r.state === 'OPEN' && can('inventory.reorder.acknowledge', r.warehouse) ? (
          <Button
            size="small"
            loading={acknowledge.isPending && acknowledge.variables?.id === r.id}
            onClick={() =>
              acknowledge.mutate(
                { id: r.id, key: crypto.randomUUID() },
                { onError: (error) => void message.error(failureOf(error, lang).text) },
              )
            }
          >
            {t('reorder.acknowledge')}
          </Button>
        ) : null,
    },
  ];

  return (
    <>
      <PageHead
        title={t('reorder.title')}
        note={t('reorder.note')}
        actions={
          <ExportButton
            report="low_stock"
            filters={{
              warehouses: list.filters.warehouse ? [list.filters.warehouse] : undefined,
            }}
            blocked={
              list.filters.state ? t('report.blockedFilters', { ns: 'analytics' }) : undefined
            }
          />
        }
      />
      <div className="card stack">
        <div className="import-options doc-head">
          <WarehousePicker
            placeholder={t('columns.warehouse')}
            activeOnly={false}
            value={list.filters.warehouse ?? null}
            onChange={(id: string | null) => list.setFilter('warehouse', id ?? undefined)}
          />
          <Select
            aria-label={t('columns.status')}
            placeholder={t('columns.status')}
            allowClear
            value={list.filters.state}
            onChange={(v: string | undefined) => list.setFilter('state', v)}
            options={REORDER_STATES.map((v) => ({ value: v, label: t(`reorder.states.${v}`) }))}
          />
        </div>
        <DataTable<ReorderEvent>
          caption={t('reorder.title')}
          rowKey={(r) => r.id}
          columns={columns}
          rows={rows.data?.results}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isFetching}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t('reorder.empty')}
          emptyText={t('reorder.emptyText')}
        />
      </div>
    </>
  );
}
export { ReorderPage as Component };
