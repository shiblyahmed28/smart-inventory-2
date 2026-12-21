import { BarcodesTab } from '@/features/identification/BarcodesTab';
import { Alert, Button, Descriptions, Space, Tabs, Tag } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useParams, useSearchParams } from 'react-router';
import { localName, useCustomFields, useMasterActions, useRecord } from '@/api/masterdata';
import type { Item, UomConversion } from '@/api/masterdata';
import { usePagedList } from '@/api/paged';
import { useCan } from '@/auth/useCan';
import { AttachmentList } from '@/components/AttachmentList';
import { AuditTrail } from '@/components/AuditTrail';
import { PageHead } from '@/components/PageHead';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { ItemLedgerTab, ItemStockTab } from '@/features/inventory/ItemTabs';
import { ItemPoolsTab } from '@/features/inventory/ItemPoolsTab';
import { useDimensions } from '@/api/pools';
import { localizeDigits } from '@/i18n/digits';
import { ConversionForm } from './ConversionsTab';
import { FieldValue } from './FieldValue';
import { RecordName } from './RecordName';

/** One item: General · UOM · Custom fields · Attachments · Audit · Stock · Ledger (`?tab=` opens one). */
export default function ItemDetailPage() {
  const { id } = useParams();
  const { t, i18n } = useTranslation('masterdata');
  const navigate = useNavigate();
  const can = useCan();
  const dims = useDimensions();
  const [search, setSearch] = useSearchParams();
  const item = useRecord<Item>('items', id);
  const actions = useMasterActions('items');

  if (item.isLoading) return <LoadingState />;
  if (item.isError || !item.data)
    return (
      <ErrorState
        title={t('items.loadErrorTitle')}
        text={t('items.loadErrorText')}
        onRetry={() => void item.refetch()}
      />
    );
  const row = item.data;
  const canEdit = can('masterdata.item.edit');
  const refresh = () => void item.refetch();

  return (
    <>
      <PageHead
        title={`${row.name_en}${row.name_bn ? ` · ${row.name_bn}` : ''}`}
        note={t('items.detailNote')}
        actions={
          canEdit && (
            <Space wrap>
              {row.is_active ? (
                <Button
                  danger
                  loading={actions.deactivate.isPending}
                  onClick={() => actions.deactivate.mutate(row.id, { onSuccess: refresh })}
                >
                  {t('deactivate', { ns: 'common' })}
                </Button>
              ) : (
                <Button
                  loading={actions.reactivate.isPending}
                  onClick={() => actions.reactivate.mutate(row.id, { onSuccess: refresh })}
                >
                  {t('reactivate', { ns: 'common' })}
                </Button>
              )}
              <Button type="primary" onClick={() => navigate(`/items/${row.id}/edit`)}>
                {t('edit', { ns: 'common' })}
              </Button>
            </Space>
          )
        }
      />
      <div className="item-badges">
        <Tag color="blue" className="mono">
          {row.sku}
        </Tag>
        {row.legacy_code && <Tag className="mono">{row.legacy_code}</Tag>}
        <Tag>{t(`trackingModes.${row.tracking_mode}`)}</Tag>
        <StatusTag status={activeStatus(row.is_active)} />
      </div>
      <div className="card">
        <Tabs
          activeKey={search.get('tab') ?? 'general'}
          onChange={(tab) => setSearch({ tab }, { replace: true })}
          destroyOnHidden
          items={[
            { key: 'general', label: t('items.tabs.general'), children: <General item={row} /> },
            { key: 'uom', label: t('items.tabs.uom'), children: <UomTab item={row} /> },
            {
              key: 'custom',
              label: t('items.tabs.custom'),
              children: <CustomValues item={row} />,
            },
            {
              key: 'files',
              label: t('items.tabs.attachments'),
              children: <AttachmentList ownerType="masterdata.item" ownerId={row.id} />,
            },
            {
              key: 'audit',
              label: t('items.tabs.audit'),
              children: <AuditTrail objectType="masterdata.item" objectId={row.id} />,
            },
            ...(can('inventory.stock.view')
              ? [
                  {
                    key: 'barcodes',
                    label: t('barcodes.tab', { ns: 'identification' }),
                    children: <BarcodesTab itemId={row.id} />,
                  },
                ]
              : []),
            ...(dims.showPool
              ? [
                  {
                    key: 'pools',
                    label: t('itemPools.label', { ns: 'inventory' }),
                    children: <ItemPoolsTab itemId={row.id} />,
                  },
                ]
              : []),
            ...(can('inventory.stock.view')
              ? [
                  {
                    key: 'stock',
                    label: t('items.tabs.stock'),
                    children: <ItemStockTab itemId={row.id} />,
                  },
                  {
                    key: 'ledger',
                    label: t('items.tabs.ledger'),
                    children: <ItemLedgerTab itemId={row.id} />,
                  },
                ]
              : []),
          ]}
        />
      </div>
    </>
  );

  function General({ item: it }: { item: Item }) {
    return (
      <>
        <Descriptions
          size="small"
          column={{ xs: 1, md: 2 }}
          bordered
          items={[
            {
              key: 'cat',
              label: t('items.category'),
              children: <RecordName resource="categories" id={it.category} />,
            },
            {
              key: 'type',
              label: t('items.itemType'),
              children: <RecordName resource="item-types" id={it.item_type} />,
            },
            {
              key: 'brand',
              label: t('items.brand'),
              children: <RecordName resource="brands" id={it.brand} />,
            },
            {
              key: 'maker',
              label: t('items.manufacturer'),
              children: <RecordName resource="manufacturers" id={it.manufacturer} />,
            },
            {
              key: 'track',
              label: t('tracking'),
              children: t(`trackingModes.${it.tracking_mode}`),
            },
            {
              key: 'ret',
              label: t('returnable'),
              children: it.is_returnable ? t('yes', { ns: 'common' }) : t('no', { ns: 'common' }),
            },
            {
              key: 'shelf',
              label: t('items.shelfLife'),
              children: it.shelf_life_days
                ? localizeDigits(it.shelf_life_days, i18n.language)
                : '—',
            },
            {
              key: 'cost',
              label: t('items.standardCost'),
              children: it.standard_cost
                ? localizeDigits(Number(it.standard_cost), i18n.language)
                : '—',
            },
            { key: 'hs', label: t('items.hsCode'), children: it.hs_code || '—' },
            { key: 'legacy', label: t('items.legacyCode'), children: it.legacy_code ?? '—' },
            {
              key: 'desc',
              label: t('items.description'),
              span: 2,
              children: it.description || '—',
            },
          ]}
        />
        {it.has_movements && (
          <Alert type="info" showIcon title={t('items.lockedNote')} style={{ marginTop: 12 }} />
        )}
      </>
    );
  }
}
export { ItemDetailPage as Component };

function UomTab({ item }: { item: Item }) {
  const { t } = useTranslation('masterdata');
  const can = useCan();
  const [adding, setAdding] = useState(false);
  const rules = usePagedList<UomConversion>('uom-conversions', '/api/v1/uom-conversions/', {
    item: item.id,
    is_active: 'true',
    page_size: 100,
  });
  return (
    <>
      <Descriptions
        size="small"
        column={{ xs: 1, md: 3 }}
        bordered
        items={[
          {
            key: 'base',
            label: t('items.baseUom'),
            children: (
              <>
                <RecordName resource="uoms" id={item.base_uom} showCode />
                {item.has_movements && (
                  <span className="hint muted"> · {t('items.lockedHint')}</span>
                )}
              </>
            ),
          },
          {
            key: 'purchase',
            label: t('items.purchaseUom'),
            children: <RecordName resource="uoms" id={item.purchase_uom} showCode />,
          },
          {
            key: 'issue',
            label: t('items.issueUom'),
            children: <RecordName resource="uoms" id={item.issue_uom} showCode />,
          },
        ]}
      />
      <div className="card-head" style={{ marginTop: 16 }}>
        <h2>{t('items.rulesTitle')}</h2>
        {can('masterdata.uom.manage') && (
          <Button onClick={() => setAdding(true)}>{t('items.addRule')}</Button>
        )}
      </div>
      <div className="muted">{t('items.rulesNote')}</div>
      {rules.isLoading ? (
        <LoadingState />
      ) : rules.isError ? (
        <ErrorState title={t('items.rulesError')} onRetry={() => void rules.refetch()} />
      ) : rules.data?.results.length ? (
        <ul>
          {rules.data.results.map((r) => (
            <li key={r.id}>
              1 <span className="mono">{r.from_code}</span> = {r.factor.replace(/\.?0+$/, '')}{' '}
              <span className="mono">{r.to_code}</span>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title={t('items.rulesEmpty')} />
      )}
      {adding && <ConversionForm item={item.id} onClose={() => setAdding(false)} />}
    </>
  );
}

function CustomValues({ item }: { item: Item }) {
  const { t, i18n } = useTranslation('masterdata');
  const can = useCan();
  const custom = useCustomFields('ITEM', item.item_type);
  if (custom.isLoading) return <LoadingState />;
  if (custom.isError)
    return <ErrorState title={t('items.fieldsError')} onRetry={() => void custom.refetch()} />;
  if (custom.fields.length === 0)
    return (
      <EmptyState
        title={t('items.noFieldsTitle')}
        text={can('masterdata.customfield.manage') ? t('items.noFieldsText') : undefined}
      />
    );
  return (
    <Descriptions
      size="small"
      column={{ xs: 1, md: 2 }}
      bordered
      items={custom.fields.map((f) => ({
        key: f.id,
        label: localName({ name_en: f.label_en, name_bn: f.label_bn }, i18n.language),
        children: <FieldValue field={f} value={item.custom_fields[f.code]} />,
      }))}
    />
  );
}
