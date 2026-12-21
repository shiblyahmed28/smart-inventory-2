import { Alert, Button, Input, Space, Table, Tag } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useIdentifierActions, useIdentifiers } from '@/api/labels';
import type { Identifier } from '@/api/labels';
import { useCan } from '@/auth/useCan';
import { EmptyState, ErrorState } from '@/components/states';
import { PrintLabelsButton } from './PrintLabelsButton';

/** The barcodes of one item: the system's own, and the maker's or supplier's ones people add. */
export function BarcodesTab({ itemId }: { itemId: string }) {
  const { t } = useTranslation('identification');
  const can = useCan();
  const rows = useIdentifiers(itemId);
  const actions = useIdentifierActions(itemId);
  const [value, setValue] = useState('');
  const manage = can('identification.identifier.manage');
  const failed = actions.add.error ?? actions.remove.error;
  const add = () => {
    if (value.trim()) actions.add.mutate(value.trim(), { onSuccess: () => setValue('') });
  };
  if (rows.isError)
    return <ErrorState title={t('barcodes.error')} onRetry={() => void rows.refetch()} />;
  return (
    <div className="stack">
      <div className="muted">{t('barcodes.note')}</div>
      <Space wrap>
        {manage && (
          <Space.Compact>
            <Input
              aria-label={t('barcodes.value')}
              placeholder={t('barcodes.value')}
              value={value}
              maxLength={200}
              onChange={(e) => setValue(e.target.value)}
              onPressEnter={add}
            />
            <Button loading={actions.add.isPending} onClick={add}>
              {t('barcodes.add')}
            </Button>
          </Space.Compact>
        )}
        <PrintLabelsButton targets={[{ type: 'ITEM', id: itemId }]} />
      </Space>
      {failed && (
        <Alert
          type="error"
          showIcon
          title={(failed as { localized?: () => string }).localized?.() ?? t('barcodes.error')}
        />
      )}
      <Table<Identifier>
        aria-label={t('barcodes.tab')}
        size="small"
        rowKey="id"
        loading={rows.isLoading}
        dataSource={rows.data?.results ?? []}
        pagination={false}
        scroll={{ x: 'max-content' }}
        locale={{ emptyText: <EmptyState title={t('barcodes.empty')} /> }}
        columns={[
          {
            title: t('barcodes.value'),
            key: 'value',
            render: (_, r) => <span className="mono">{r.value}</span>,
          },
          {
            title: t('barcodes.type'),
            key: 'type',
            render: (_, r) => (
              <Tag>{r.is_internal ? t('barcodes.internal') : t('barcodes.external')}</Tag>
            ),
          },
          {
            title: '',
            key: 'remove',
            render: (_, r) =>
              manage && !r.is_internal ? (
                <Button size="small" danger onClick={() => actions.remove.mutate(r.id)}>
                  {t('barcodes.remove')}
                </Button>
              ) : null,
          },
        ]}
      />
    </div>
  );
}
