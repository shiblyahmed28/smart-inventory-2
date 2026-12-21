import { Alert, App as AntApp, Button, Input, List, Select, Space, Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { errorText } from '@/api/errors';
import { useIdempotencyKey } from '@/api/idempotency';
import { useRequisitionActions, useRequisitions, useSlots, useStores } from '@/api/requisitions';
import type { RequisitionRow } from '@/api/requisitions';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { formatDateTime } from '@/components/datetime';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { useListState } from '@/components/useListState';
import { localizeDigits, formatDocNo } from '@/i18n/digits';
import { formatDay } from '../../inventory/common';
import { STATE_COLORS } from './common';

/** What the store still has to hand over, and the times it offers for collecting. */
export default function QueuePage() {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const list = useListState({});
  const rows = useRequisitions({ ...list.params, queue: 'true' });

  const columns: TableColumnsType<RequisitionRow> = [
    {
      title: t('req.number'),
      key: 'number',
      render: (_, r) => (
        <Link className="mono" to={`/requisitions/${r.id}`}>
          {formatDocNo(r.number)}
        </Link>
      ),
    },
    { title: t('req.requester'), key: 'requester', dataIndex: 'requester_name' },
    { title: t('req.store'), key: 'store', dataIndex: 'warehouse_code' },
    {
      title: t('req.priority'),
      key: 'priority',
      render: (_, r) => t(`req.priorities.${r.priority}`),
    },
    {
      title: t('req.requiredBy'),
      key: 'when',
      render: (_, r) => formatDay(r.required_by, lang),
    },
    {
      title: t('req.status'),
      key: 'state',
      render: (_, r) => <Tag color={STATE_COLORS[r.state]}>{t(`req.states.${r.state}`)}</Tag>,
    },
    {
      title: '',
      key: 'issue',
      render: (_, r) => (
        <Link to={`/requisitions/${r.id}/issue`}>
          <Button size="small" type="primary">
            {t('req.issue')}
          </Button>
        </Link>
      ),
    },
  ];

  return (
    <>
      <PageHead title={t('req.queueTitle')} note={t('req.queueNote')} />
      <div className="card">
        <DataTable<RequisitionRow>
          caption={t('req.queueTitle')}
          rowKey={(r) => r.id}
          columns={columns}
          rows={rows.data?.results}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isFetching}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t('req.queueEmpty')}
          emptyText={t('req.queueEmptyText')}
        />
      </div>
      <Times />
    </>
  );
}
export { QueuePage as Component };

function Times() {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const can = useCan();
  const { message } = AntApp.useApp();
  const stores = useStores();
  const { addSlot, removeSlot } = useRequisitionActions();
  const idempotency = useIdempotencyKey();
  const [warehouse, setWarehouse] = useState<string>();
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [capacity, setCapacity] = useState('1');
  const [failure, setFailure] = useState<string>();
  const mine = (stores.data ?? []).filter((s) => can('workflow.requisition.issue', s.id));
  const store = warehouse ?? mine[0]?.id;
  const slots = useSlots(store);

  const failed = (error: unknown) => {
    idempotency.renew();
    setFailure(errorText(error));
  };
  const add = () => {
    setFailure(undefined);
    addSlot.mutate(
      {
        warehouse: store!,
        starts_at: new Date(start).toISOString(),
        ends_at: new Date(end).toISOString(),
        capacity: Number(capacity) || 1,
        key: idempotency.key(),
      },
      {
        onSuccess: () => {
          idempotency.renew();
          void message.success(t('req.done.slotAdded'));
        },
        onError: failed,
      },
    );
  };
  const field = (label: string, value: string, set: (v: string) => void, type: string) => (
    <label>
      {label}
      <Input
        type={type}
        value={value}
        min={type === 'number' ? 1 : undefined}
        onChange={(e) => {
          idempotency.renew();
          set(e.target.value);
        }}
      />
    </label>
  );

  if (stores.isLoading) return <LoadingState />;
  if (stores.isError)
    return (
      <div className="card">
        <ErrorState title={t('req.loadError')} onRetry={() => void stores.refetch()} />
      </div>
    );
  return (
    <section className="card stack" aria-label={t('req.times')}>
      <h3>{t('req.times')}</h3>
      {failure && <Alert type="error" showIcon title={failure} />}
      <div className="import-options doc-head">
        <label>
          {t('req.store')}
          <Select
            aria-label={t('req.timesStore')}
            value={store}
            onChange={setWarehouse}
            options={mine.map((s) => ({ value: s.id, label: s.code }))}
          />
        </label>
        {field(t('req.from'), start, setStart, 'datetime-local')}
        {field(t('req.to'), end, setEnd, 'datetime-local')}
        {field(t('req.capacity'), capacity, setCapacity, 'number')}
        <div>
          <Button
            type="primary"
            disabled={!store || !start || !end}
            loading={addSlot.isPending}
            onClick={add}
          >
            {t('req.addSlot')}
          </Button>
        </div>
      </div>
      {slots.isLoading ? (
        <LoadingState />
      ) : slots.isError ? (
        <ErrorState title={t('req.loadError')} onRetry={() => void slots.refetch()} />
      ) : !slots.data?.results.length ? (
        <EmptyState title={t('req.noSlots')} />
      ) : (
        <List
          size="small"
          dataSource={slots.data.results}
          renderItem={(slot) => (
            <List.Item
              key={slot.id}
              actions={[
                <Button
                  key="remove"
                  size="small"
                  danger
                  onClick={() =>
                    removeSlot.mutate(
                      { id: slot.id, key: idempotency.key() },
                      { onSuccess: () => idempotency.renew(), onError: failed },
                    )
                  }
                >
                  {t('req.removeSlot')}
                </Button>,
              ]}
            >
              <Space wrap>
                <span>
                  {formatDateTime(slot.starts_at, lang)} – {formatDateTime(slot.ends_at, lang)}
                </span>
                <span className="muted">
                  {t('req.taken', {
                    taken: localizeDigits(slot.taken ?? 0, lang),
                    capacity: localizeDigits(slot.capacity, lang),
                  })}
                </span>
              </Space>
            </List.Item>
          )}
        />
      )}
    </section>
  );
}
