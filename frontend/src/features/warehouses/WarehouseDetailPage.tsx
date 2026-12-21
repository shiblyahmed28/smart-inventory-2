import { Button, Descriptions, Space, Tabs, Tag } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import { ApiError } from '@/api/errors';
import { localLabel, useCustomFields } from '@/api/masterdata';
import { useWarehouse, useWarehouseActions } from '@/api/warehouses';
import { useCan } from '@/auth/useCan';
import { AuditTrail } from '@/components/AuditTrail';
import { PageHead } from '@/components/PageHead';
import { ErrorState, LoadingState } from '@/components/states';
import { StockTable } from '@/features/inventory/ItemTabs';
import { FieldValue } from '@/features/masterdata/FieldValue';
import { localizeDigits } from '@/i18n/digits';
import { LocationsTab } from './LocationsTab';
import { PoliciesTab } from './PoliciesTab';
import { StatusChip } from './StatusChip';
import { TeamTab } from './TeamTab';
import { WarehouseForm } from './WarehouseForm';

const TABS = ['locations', 'stock', 'team', 'policies', 'audit'] as const;

/** One warehouse: Locations (tree) · Stock · Team · Policies · Audit. The server answers 404 for a warehouse outside the
 * person's scope or of another organization; this page then says "not found" and nothing else. */
export default function WarehouseDetailPage() {
  const { id } = useParams();
  const { t, i18n } = useTranslation('warehouses');
  const navigate = useNavigate();
  const can = useCan();
  const [params, setParams] = useSearchParams();
  const warehouse = useWarehouse(id);
  const actions = useWarehouseActions();
  const [editing, setEditing] = useState(false);
  const custom = useCustomFields('WAREHOUSE');

  if (warehouse.isLoading) return <LoadingState />;
  if (warehouse.error instanceof ApiError && warehouse.error.status === 404)
    return (
      <ErrorState
        title={t('detail.notFoundTitle')}
        text={t('detail.notFoundText')}
        onRetry={() => navigate('/warehouses')}
      />
    );
  if (warehouse.isError || !warehouse.data)
    return (
      <ErrorState
        title={t('detail.loadErrorTitle')}
        text={t('detail.loadErrorText')}
        onRetry={() => void warehouse.refetch()}
      />
    );
  const row = warehouse.data;
  const canEdit = can('warehouses.warehouse.edit', row.id);
  const tab = TABS.find((x) => x === params.get('tab')) ?? 'locations';
  const name = (i18n.language === 'bn' && row.name_bn) || row.name_en;

  return (
    <>
      <PageHead
        title={`${row.code} · ${name}`}
        note={t('detail.note')}
        actions={
          <Space wrap>
            <Link to="/warehouses">
              <Button>{t('detail.back')}</Button>
            </Link>
            {canEdit && (
              <>
                {row.is_active ? (
                  <Button
                    danger
                    loading={actions.deactivate.isPending}
                    onClick={() =>
                      actions.deactivate.mutate(row.id, {
                        onSuccess: () => void warehouse.refetch(),
                      })
                    }
                  >
                    {t('deactivate', { ns: 'common' })}
                  </Button>
                ) : (
                  <Button
                    loading={actions.reactivate.isPending}
                    onClick={() =>
                      actions.reactivate.mutate(row.id, {
                        onSuccess: () => void warehouse.refetch(),
                      })
                    }
                  >
                    {t('reactivate', { ns: 'common' })}
                  </Button>
                )}
                <Button type="primary" onClick={() => setEditing(true)}>
                  {t('edit', { ns: 'common' })}
                </Button>
              </>
            )}
          </Space>
        }
      />
      <div className="item-badges">
        <StatusChip status={row.status} />
        <Tag>{t(`types.${row.warehouse_type}`)}</Tag>
        {row.org_unit_code && <Tag className="mono">{row.org_unit_code}</Tag>}
      </div>
      <div className="card" style={{ marginBottom: 16 }}>
        <Descriptions
          size="small"
          column={{ xs: 1, md: 3 }}
          items={[
            { key: 'address', label: t('form.address'), children: row.address || '—' },
            {
              key: 'geo',
              label: t('detail.coordinates'),
              children: row.latitude && row.longitude ? `${row.latitude}, ${row.longitude}` : '—',
            },
            {
              key: 'count',
              label: t('columns.locations'),
              children: localizeDigits(row.location_count, i18n.language),
            },
            ...custom.fields.map((field) => ({
              key: `cf-${field.code}`,
              label: localLabel(field, i18n.language),
              children: <FieldValue field={field} value={row.custom_fields?.[field.code]} />,
            })),
          ]}
        />
      </div>
      <div className="card">
        <Tabs
          activeKey={tab}
          onChange={(key) => setParams(key === 'locations' ? {} : { tab: key }, { replace: true })}
          items={[
            {
              key: 'locations',
              label: t('tabs.locations'),
              children: <LocationsTab warehouse={row} />,
            },
            ...(can('inventory.stock.view', row.id)
              ? [
                  {
                    key: 'stock',
                    label: t('tabs.stock'),
                    children: <StockTable filter={{ warehouse: row.id }} />,
                  },
                ]
              : []),
            { key: 'team', label: t('tabs.team'), children: <TeamTab warehouse={row} /> },
            {
              key: 'policies',
              label: t('tabs.policies'),
              children: <PoliciesTab warehouse={row} />,
            },
            {
              key: 'audit',
              label: t('tabs.audit'),
              children: <AuditTrail objectType="warehouses.warehouse" objectId={row.id} />,
            },
          ]}
        />
      </div>
      {editing && (
        <WarehouseForm
          editing={row}
          onClose={() => setEditing(false)}
          onSaved={() => void warehouse.refetch()}
        />
      )}
    </>
  );
}
export { WarehouseDetailPage as Component };
