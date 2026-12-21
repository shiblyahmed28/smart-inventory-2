import { Drawer, Table } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useStockQuery } from '@/api/inventory';
import type { StockRow, Unit } from '@/api/inventory';
import type { Page } from '@/api/paged';
import { EmptyState, ErrorState } from '@/components/states';
import { localizeDigits } from '@/i18n/digits';
import { PrintLabelsButton } from '@/features/identification/PrintLabelsButton';
import { itemName } from './common';

/** Drill-down of one serialized stock row: the units of that item at that location in that status. */
export function UnitsDrawer({ row, onClose }: { row: StockRow; onClose: () => void }) {
  const { t, i18n } = useTranslation('inventory');
  const [page, setPage] = useState(1);
  const units = useStockQuery<Page<Unit>>('units', '/api/v1/units/', {
    item: row.item,
    current_location: row.location,
    status: row.status,
    lot: row.lot ?? undefined,
    page,
    page_size: 25,
  });
  return (
    <Drawer
      open
      onClose={onClose}
      title={`${itemName(row, i18n.language)} · ${row.warehouse_code} / ${row.location_code}`}
      extra={
        <PrintLabelsButton
          size="small"
          showCount
          targets={(units.data?.results ?? []).map((u) => ({ type: 'UNIT', id: u.id }))}
        />
      }
    >
      {units.isError ? (
        <ErrorState title={t('units.error')} onRetry={() => void units.refetch()} />
      ) : (
        <Table<Unit>
          aria-label={t('units.title')}
          size="small"
          rowKey="id"
          loading={units.isLoading}
          dataSource={units.data?.results ?? []}
          scroll={{ x: 'max-content' }}
          locale={{ emptyText: <EmptyState title={t('units.empty')} /> }}
          pagination={{
            current: page,
            total: units.data?.count ?? 0,
            pageSize: 25,
            showSizeChanger: false,
            hideOnSinglePage: true,
            onChange: setPage,
          }}
          columns={[
            {
              title: t('units.oid'),
              key: 'oid',
              render: (_, u) => (
                <Link className="mono" to={`/stock/units/${u.id}`}>
                  {localizeDigits(u.oid, 'en')}
                </Link>
              ),
            },
            { title: t('units.serial'), key: 'serial', render: (_, u) => u.serial_no || '—' },
            { title: t('units.parent'), key: 'parent', render: (_, u) => u.parent_oid ?? '—' },
          ]}
        />
      )}
    </Drawer>
  );
}
