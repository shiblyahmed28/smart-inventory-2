import { Button, Checkbox, Descriptions, Select, Tag, TreeSelect } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { STOCK_STATES, useStockQuery } from '@/api/inventory';
import type { StockRow, StockTotals } from '@/api/inventory';
import { useCategoryTree } from '@/api/masterdata';
import type { CategoryNode } from '@/api/masterdata';
import { localName } from '@/api/masterdata';
import type { Page } from '@/api/paged';
import { useDimensions } from '@/api/pools';
import { DataTable } from '@/components/DataTable';
import { ExportButton } from '@/components/ExportButton';
import { FilterBar } from '@/components/FilterBar';
import { LocationTreeSelect } from '@/components/LocationTreeSelect';
import { MoneyText, QtyText } from '@/components/MoneyText';
import { PageHead } from '@/components/PageHead';
import { useListState } from '@/components/useListState';
import { WarehousePicker } from '@/components/WarehousePicker';
import { formatDay, itemName, StockNav } from './common';
import { DateFilter, StatusFilter } from './filters';
import { SavedFilters } from './SavedFilters';
import { UnitsDrawer } from './UnitsDrawer';

/** The mockup's badge per tracking mode (serialized: primary, lot: info, bulk: muted). */
const TRACKING_TAG: Record<string, { color?: string; className?: string }> = {
  SERIALIZED: { className: 'tag-primary' },
  LOT: { color: 'processing' },
};

type StockPageData = Page<StockRow> & { totals: StockTotals };
type StockFilters = {
  warehouse?: string;
  location?: string;
  category?: string;
  status_code?: string;
  pool?: string;
  grade?: string;
  expiry_from?: string;
  expiry_to?: string;
  include_zero?: string;
};

const rowKey = (r: StockRow) =>
  `${r.location}:${r.item}:${r.lot ?? ''}:${r.status}:${r.pool}:${r.grade}`;

interface TreeNode {
  value: string;
  title: string;
  children: TreeNode[];
}
const toTree = (nodes: CategoryNode[], language: string): TreeNode[] =>
  nodes.map((n) => ({
    value: n.id,
    title: localName(n, language),
    children: toTree(n.children, language),
  }));

export default function StockPage() {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const list = useListState<StockFilters>({});
  const categories = useCategoryTree(false);
  const dims = useDimensions();
  const [units, setUnits] = useState<StockRow | null>(null);
  const stock = useStockQuery<StockPageData>('stock', '/api/v1/stock/', {
    ...list.params,
    ordering: undefined,
  });
  const totals = stock.data?.totals;
  // the report has no such filters: a file would hold more than the screen shows
  const unexportable = (
    [
      'location',
      'status_code',
      'pool',
      'grade',
      'expiry_from',
      'expiry_to',
      'include_zero',
    ] as const
  ).some((key) => Boolean(list.filters[key]));

  const columns: TableColumnsType<StockRow> = [
    {
      title: t('columns.sku'),
      key: 'sku',
      render: (_, r) => <span className="mono">{r.item_code}</span>,
    },
    {
      title: t('columns.item'),
      key: 'item',
      render: (_, r) => <Link to={`/items/${r.item}?tab=stock`}>{itemName(r, lang)}</Link>,
    },
    {
      title: t('columns.place'),
      key: 'place',
      render: (_, r) => <span className="mono">{`${r.warehouse_code} / ${r.location_code}`}</span>,
    },
    {
      title: t('columns.tracking'),
      key: 'tracking',
      render: (_, r) => (
        <Tag {...TRACKING_TAG[r.tracking_mode]}>{t(`tracking.${r.tracking_mode}`)}</Tag>
      ),
    },
    {
      title: t('columns.lot'),
      key: 'lot',
      render: (_, r) =>
        r.lot_no ? (
          <>
            {r.lot_no}
            {r.expiry_date && <div className="muted">{formatDay(r.expiry_date, lang)}</div>}
          </>
        ) : (
          '—'
        ),
    },
    ...(dims.showPool
      ? [
          {
            title: t('columns.pool'),
            key: 'pool',
            render: (_: unknown, r: StockRow) => r.pool_code,
          },
        ]
      : []),
    ...(dims.showGrade
      ? [
          {
            title: t('columns.grade'),
            key: 'grade',
            render: (_: unknown, r: StockRow) => r.grade_code,
          },
        ]
      : []),
    {
      title: t('columns.onHand'),
      key: 'on_hand',
      align: 'right',
      render: (_, r) => <QtyText value={r.on_hand} uom={r.uom_code} />,
    },
    {
      title: t('columns.reserved'),
      key: 'reserved',
      align: 'right',
      render: (_, r) => <QtyText value={r.reserved} uom={r.uom_code} />,
    },
    {
      title: t('columns.available'),
      key: 'available',
      align: 'right',
      render: (_, r) => <QtyText value={r.available} uom={r.uom_code} />,
    },
    { title: t('columns.uom'), key: 'uom', render: (_, r) => r.uom_code },
    {
      title: t('columns.value'),
      key: 'value',
      align: 'right',
      render: (_, r) => <MoneyText value={r.value} />,
    },
    {
      title: t('columns.status'),
      key: 'status',
      render: (_, r) => (
        <Tag color={r.status_code === 'AVAILABLE' ? 'success' : 'warning'}>
          {t(`statuses.${r.status_code}`, r.status_code)}
        </Tag>
      ),
    },
    {
      title: '',
      key: 'open',
      render: (_, r) =>
        r.tracking_mode === 'SERIALIZED' && (
          <Button size="small" onClick={() => setUnits(r)}>
            {t('units.show')}
          </Button>
        ),
    },
  ];

  return (
    <>
      <PageHead
        title={t('stock.title')}
        note={t('stock.note')}
        actions={
          <ExportButton
            report="stock_balance"
            filters={{
              warehouses: list.filters.warehouse ? [list.filters.warehouse] : undefined,
              category: list.filters.category,
              search: list.search || undefined,
            }}
            blocked={unexportable ? t('report.blockedFilters', { ns: 'analytics' }) : undefined}
          />
        }
      />
      <StockNav />
      {totals && (
        <div className="card">
          <Descriptions
            title={t('stockStates.title')}
            size="small"
            column={{ xs: 2, sm: 3, lg: 6 }}
            layout="vertical"
            items={STOCK_STATES.map((state) => ({
              key: state,
              label: t(`stockStates.${state}`),
              children: <QtyText value={totals.states[state]} />,
            }))}
          />
        </div>
      )}
      <div className="card">
        <FilterBar
          search={list.search}
          onSearch={list.setSearch}
          onReset={list.reset}
          searchLabel={t('stock.search')}
        >
          <div className="filter-wide">
            <WarehousePicker
              value={list.filters.warehouse}
              onChange={(v: string | null) => {
                list.setFilter('warehouse', v ?? undefined);
                list.setFilter('location', undefined);
              }}
              activeOnly={false}
            />
          </div>
          {list.filters.warehouse && (
            <div className="filter-wide">
              <LocationTreeSelect
                warehouse={list.filters.warehouse}
                value={list.filters.location}
                onChange={(v) => list.setFilter('location', v ?? undefined)}
                withoutSystem={false}
              />
            </div>
          )}
          <TreeSelect
            allowClear
            showSearch
            treeNodeFilterProp="title"
            placeholder={t('stock.category')}
            aria-label={t('stock.category')}
            value={list.filters.category}
            onChange={(v: string | undefined) => list.setFilter('category', v)}
            treeData={toTree(categories.data ?? [], lang)}
            style={{ minWidth: 180 }}
          />
          <StatusFilter
            value={list.filters.status_code}
            onChange={(v) => list.setFilter('status_code', v)}
          />
          {(['pool', 'grade'] as const).map(
            (field) =>
              (field === 'pool' ? dims.showPool : dims.showGrade) && (
                <Select
                  key={field}
                  allowClear
                  placeholder={t(`columns.${field}`)}
                  aria-label={t(`columns.${field}`)}
                  value={list.filters[field]}
                  onChange={(v?: string) => list.setFilter(field, v)}
                  style={{ minWidth: 160 }}
                  options={(field === 'pool' ? dims.pools : dims.grades).map((r) => ({
                    value: r.id,
                    label: localName(r, lang),
                  }))}
                />
              ),
          )}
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
          <Checkbox
            checked={list.filters.include_zero === 'true'}
            onChange={(e) => list.setFilter('include_zero', e.target.checked ? 'true' : undefined)}
          >
            {t('stock.includeZero')}
          </Checkbox>
          {/* FUTURE(8.5): "only below reorder point" (meanwhile the Low stock screen lists them). */}
          <SavedFilters
            screen="stock"
            current={{ ...list.filters, search: list.search || undefined }}
            onApply={({ search, ...filters }) => {
              list.reset();
              list.setSearch(search ?? '');
              for (const [key, value] of Object.entries(filters))
                list.setFilter(key as keyof StockFilters, value);
            }}
          />
        </FilterBar>
        <DataTable<StockRow>
          caption={t('stock.title')}
          columns={columns}
          rows={stock.data?.results}
          rowKey={rowKey}
          total={stock.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={stock.isLoading || stock.isPlaceholderData}
          error={stock.error}
          onRetry={() => void stock.refetch()}
          emptyTitle={t('stock.empty')}
          emptyText={t('stock.emptyText')}
          totals={
            totals && {
              label: t('stock.totalScope'),
              cells: {
                on_hand: <QtyText value={totals.on_hand} />,
                reserved: <QtyText value={totals.reserved} />,
                available: <QtyText value={totals.available} />,
                value: <MoneyText value={totals.value} />,
              },
            }
          }
        />
      </div>
      {units && <UnitsDrawer row={units} onClose={() => setUnits(null)} />}
    </>
  );
}
export { StockPage as Component };
