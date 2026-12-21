import { Button, Select } from 'antd';
import { useState } from 'react';
import type { Key } from 'react';
import type { TableColumnsType } from 'antd';
import { Link, useNavigate } from 'react-router';
import { useTranslation } from 'react-i18next';
import { TRACKING_MODES, localName } from '@/api/masterdata';
import type { Item } from '@/api/masterdata';
import { usePagedList } from '@/api/paged';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { FilterBar } from '@/components/FilterBar';
import { PageHead } from '@/components/PageHead';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { useListState } from '@/components/useListState';
import { PrintLabelsButton } from '@/features/identification/PrintLabelsButton';
import { RecordName } from './RecordName';
import { BrandSelect, CategoryTreeSelect, ItemTypeSelect } from './selects';

type Filters = {
  category?: string;
  item_type?: string;
  brand?: string;
  tracking_mode?: string;
  is_active?: string;
};

/** The item list: search by SKU, name (English or Bangla) or legacy code, filters, and a column chooser. */
export default function ItemsPage() {
  const { t, i18n } = useTranslation('masterdata');
  const navigate = useNavigate();
  const can = useCan();
  const list = useListState<Filters>({});
  const [picked, setPicked] = useState<Key[]>([]);
  const items = usePagedList<Item>('items', '/api/v1/items/', list.params);

  const columns: TableColumnsType<Item> = [
    {
      title: t('items.sku'),
      key: 'code',
      sorter: true,
      render: (_, i) => (
        <Link to={`/items/${i.id}`} className="mono">
          {i.sku}
        </Link>
      ),
    },
    {
      title: t('name'),
      key: 'name_en',
      sorter: true,
      render: (_, i) => (
        <span>
          {localName(i, i18n.language)}
          {i.name_bn && i18n.language !== 'bn' && <span className="muted"> · {i.name_bn}</span>}
        </span>
      ),
    },
    {
      title: t('items.category'),
      key: 'category',
      render: (_, i) => <RecordName resource="categories" id={i.category} />,
    },
    {
      title: t('items.itemType'),
      key: 'item_type',
      render: (_, i) => <RecordName resource="item-types" id={i.item_type} />,
    },
    {
      title: t('tracking'),
      key: 'tracking_mode',
      render: (_, i) => t(`trackingModes.${i.tracking_mode}`),
    },
    {
      title: t('items.baseUom'),
      key: 'base_uom',
      render: (_, i) => <RecordName resource="uoms" id={i.base_uom} showCode />,
    },
    {
      title: t('items.brand'),
      key: 'brand',
      render: (_, i) => <RecordName resource="brands" id={i.brand} />,
    },
    {
      title: t('items.legacyCode'),
      key: 'legacy_code',
      render: (_, i) => i.legacy_code ?? '—',
    },
    { title: t('items.hsCode'), dataIndex: 'hs_code', key: 'hs_code' },
    {
      title: t('status'),
      key: 'is_active',
      render: (_, i) => <StatusTag status={activeStatus(i.is_active)} />,
    },
  ];

  return (
    <>
      <PageHead
        title={t('items.title')}
        note={t('items.note')}
        actions={
          <>
            {picked.length > 0 && (
              <PrintLabelsButton
                showCount
                targets={picked.map((id) => ({ type: 'ITEM', id: String(id) }))}
              />
            )}
            {can('imports.job.run') && (
              <Button onClick={() => navigate('/admin/imports')}>{t('items.import')}</Button>
            )}
            {can('masterdata.item.create') && (
              <Button type="primary" onClick={() => navigate('/items/new')}>
                {t('items.new')}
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
          searchLabel={t('items.search')}
        >
          <div style={{ minWidth: 200 }}>
            <CategoryTreeSelect
              value={list.filters.category}
              onChange={(v) => list.setFilter('category', v ?? undefined)}
              placeholder={t('items.category')}
            />
          </div>
          <div style={{ minWidth: 160 }}>
            <ItemTypeSelect
              value={list.filters.item_type}
              onChange={(v) => list.setFilter('item_type', v ?? undefined)}
              placeholder={t('items.itemType')}
            />
          </div>
          <div style={{ minWidth: 160 }}>
            <BrandSelect
              value={list.filters.brand}
              onChange={(v) => list.setFilter('brand', v ?? undefined)}
              placeholder={t('items.brand')}
            />
          </div>
          <Select
            allowClear
            placeholder={t('tracking')}
            aria-label={t('tracking')}
            value={list.filters.tracking_mode}
            onChange={(v) => list.setFilter('tracking_mode', v)}
            style={{ minWidth: 140 }}
            options={TRACKING_MODES.map((m) => ({ value: m, label: t(`trackingModes.${m}`) }))}
          />
          <Select
            allowClear
            placeholder={t('status')}
            aria-label={t('status')}
            value={list.filters.is_active}
            onChange={(v) => list.setFilter('is_active', v)}
            style={{ minWidth: 140 }}
            options={[
              { value: 'true', label: t('active', { ns: 'common' }) },
              { value: 'false', label: t('inactive', { ns: 'common' }) },
            ]}
          />
        </FilterBar>
        <DataTable<Item>
          caption={t('items.title')}
          selection={
            can('identification.label.print') ? { keys: picked, onChange: setPicked } : undefined
          }
          rowKey={(i) => i.id}
          columns={columns}
          rows={items.data?.results}
          total={items.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={items.isLoading || items.isFetching}
          error={items.error}
          onRetry={() => void items.refetch()}
          emptyTitle={t('items.emptyTitle')}
          emptyText={can('masterdata.item.create') ? t('items.emptyText') : undefined}
          hiddenByDefault={['brand', 'legacy_code', 'hs_code', 'base_uom']}
        />
      </div>
    </>
  );
}
export { ItemsPage as Component };
