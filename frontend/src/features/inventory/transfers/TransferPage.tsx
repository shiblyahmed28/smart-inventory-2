import { formatDocNo } from '@/i18n/digits';
import { Alert, App as AntApp, Button, Descriptions, Space, Table, Tag, Timeline } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router';
import { useIdempotencyKey } from '@/api/idempotency';
import { useTransfer, useTransferActions } from '@/api/transfers';
import type { TransferDetail, TransferLine } from '@/api/transfers';
import { useCan } from '@/auth/useCan';
import { ApprovalTimeline } from '@/components/ApprovalTimeline';
import { AuditTrail } from '@/components/AuditTrail';
import { formatDateTime } from '@/components/datetime';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { ApiError } from '@/api/client';
import { formatQty } from '@/i18n/decimal';
import { itemName } from '../common';
import { heldIn } from '../dimensions';
import { useDimensions } from '@/api/pools';
import { failureOf } from '../documents/DocumentForm';
import { hasQty, STATE_COLORS } from './common';
import { ReceiveDialog, ResolveDialog } from './Dialogs';
import { TransferForm } from './TransferForm';

/** A new transfer, a draft, or one on its way. */
export default function TransferPage() {
  const { id } = useParams();
  const { t } = useTranslation('inventory');
  const can = useCan();
  const found = useTransfer(id);

  if (!id) {
    return (
      <>
        <PageHead title={t('transfer.new')} note={t('transfer.note')} />
        {can('inventory.transfer.create') ? (
          <TransferForm />
        ) : (
          <div className="card">
            <EmptyState title={t('doc.notAllowed')} />
          </div>
        )}
      </>
    );
  }
  if (found.isLoading) return <LoadingState />;
  if (found.isError || !found.data)
    return found.error instanceof ApiError && found.error.status === 404 ? (
      <ErrorState title={t('transfer.notFound')} />
    ) : (
      <ErrorState title={t('transfer.loadError')} onRetry={() => void found.refetch()} />
    );
  const transfer = found.data;
  if (
    transfer.state === 'DRAFT' &&
    transfer.history.length === 0 && // once sent and reversed, its lines are history
    can('inventory.transfer.create', transfer.source_warehouse)
  ) {
    return (
      <>
        <PageHead
          title={`${formatDocNo(transfer.number)} · ${t('states.DRAFT')}`}
          note={t('transfer.note')}
        />
        <TransferForm key={transfer.id} transfer={transfer} />
        <Approvals transfer={transfer} />
      </>
    );
  }
  return <Detail transfer={transfer} />;
}
export { TransferPage as Component };

const Approvals = ({ transfer }: { transfer: TransferDetail }) => (
  <ApprovalTimeline
    documentType="transfer"
    documentId={transfer.id}
    warehouse={transfer.source_warehouse}
    version={transfer.version}
    isDraft={transfer.state === 'DRAFT'}
    submitPermission="inventory.transfer.create"
  />
);

function Detail({ transfer }: { transfer: TransferDetail }) {
  const { t, i18n } = useTranslation('inventory');
  const dims = useDimensions();
  const lang = i18n.language;
  const can = useCan();
  const { message } = AntApp.useApp();
  const { step } = useTransferActions();
  const idempotency = useIdempotencyKey();
  const [dialog, setDialog] = useState<'receive' | 'resolve'>();
  const [failure, setFailure] = useState<string>();
  const open = ['DISPATCHED', 'PARTIALLY_RECEIVED'].includes(transfer.state);
  const waiting = ['DRAFT', 'APPROVED'].includes(transfer.state);
  const at = (value: string | null) => formatDateTime(value, lang);

  const run = (name: 'approve' | 'dispatch' | 'cancel') => {
    setFailure(undefined);
    step.mutate(
      { id: transfer.id, step: name, key: idempotency.key() },
      {
        onSuccess: (done) => {
          idempotency.renew();
          // a chain with more steps: the approval was recorded and the draft waits for the next person
          if (name === 'approve' && done.state === 'DRAFT') {
            void message.warning(t('warnings.approval_pending'));
          } else void message.success(t(`transfer.done.${name}`));
        },
        onError: (error) => {
          idempotency.renew();
          setFailure(failureOf(error, lang).text);
        },
      },
    );
  };

  const amount = (value: string, uom: string) => formatQty(value, lang, uom);
  const column = (key: keyof TransferLine & string, title: string) => ({
    title,
    key,
    align: 'right' as const,
    render: (_: unknown, l: TransferLine) => amount(l[key] as string, l.uom_code),
  });
  const columns: TableColumnsType<TransferLine> = [
    {
      title: t('columns.item'),
      key: 'item',
      render: (_, l) => (
        <>
          <span className="mono">{l.item_code}</span> {itemName(l, lang)}
          {l.oid && <span className="mono"> · {l.oid}</span>}
          {l.lot_number && <span className="muted"> · {l.lot_number}</span>}
          <span className="muted">{heldIn(l, dims)}</span>
        </>
      ),
    },
    {
      title: t('transfer.from'),
      key: 'from',
      render: (_, l) => <span className="mono">{l.from_location_code}</span>,
    },
    {
      title: t('columns.qty'),
      key: 'qty',
      align: 'right',
      render: (_, l) => `${amount(l.qty, l.uom_code)} ${l.uom_code}`,
    },
    column('received', t('transfer.received')),
    column('returned', t('transfer.returned')),
    column('written_off', t('transfer.writtenOff')),
    column('outstanding', t('transfer.outstanding')),
  ];

  const timeline = [
    {
      key: 'created',
      content: t('transfer.created', {
        by: transfer.created_by_name ?? '—',
        at: at(transfer.created_at),
      }),
    },
    ...(transfer.approved_at
      ? [
          {
            key: 'approved',
            content: t('transfer.approved', {
              by: transfer.approved_by_name ?? '—',
              at: at(transfer.approved_at),
            }),
          },
        ]
      : []),
    ...transfer.history.map((event) => ({
      key: event.transaction,
      color: event.state === 'REVERSED' ? 'gray' : event.kind === 'WRITE_OFF' ? 'red' : 'blue',
      content: (
        <>
          {t(`transfer.events.${event.kind}`)}{' '}
          <Link className="mono" to={`/stock/transactions/${event.transaction}`}>
            {formatDocNo(event.number)}
          </Link>{' '}
          <span className="muted">{at(event.posted_at)}</span>
          {event.state === 'REVERSED' && <Tag>{t('states.REVERSED')}</Tag>}
        </>
      ),
    })),
  ];

  return (
    <>
      <PageHead
        title={formatDocNo(transfer.number)}
        note={`${transfer.source_warehouse_code} → ${transfer.destination_warehouse_code}`}
        actions={
          <Space wrap className="no-print">
            {transfer.state === 'DRAFT' &&
              can('inventory.transfer.approve', transfer.source_warehouse) && (
                <Button loading={step.isPending} onClick={() => run('approve')}>
                  {t('transfer.approve')}
                </Button>
              )}
            {waiting && can('inventory.transfer.dispatch', transfer.source_warehouse) && (
              <Button type="primary" loading={step.isPending} onClick={() => run('dispatch')}>
                {t('transfer.dispatch')}
              </Button>
            )}
            {waiting && can('inventory.transfer.create', transfer.source_warehouse) && (
              <Button danger disabled={step.isPending} onClick={() => run('cancel')}>
                {t('transfer.cancel')}
              </Button>
            )}
            {open && can('inventory.transfer.receive', transfer.destination_warehouse) && (
              <Button type="primary" onClick={() => setDialog('receive')}>
                {t('transfer.receive')}
              </Button>
            )}
            {open &&
              transfer.lines.some((l) => hasQty(l.outstanding)) &&
              can('inventory.transfer.approve', transfer.destination_warehouse) && (
                <Button onClick={() => setDialog('resolve')}>{t('transfer.resolve')}</Button>
              )}
          </Space>
        }
      />
      <div className="item-badges">
        <Tag color={STATE_COLORS[transfer.state]}>{t(`transfer.states.${transfer.state}`)}</Tag>
      </div>
      {transfer.state === 'PARTIALLY_RECEIVED' && (
        <Alert type="warning" showIcon title={t('transfer.short')} />
      )}
      {failure && <Alert type="error" showIcon title={failure} />}
      <Approvals transfer={transfer} />
      <div className="card stack">
        <Descriptions
          size="small"
          column={{ xs: 1, md: 2 }}
          bordered
          items={[
            { key: 'from', label: t('transfer.source'), children: transfer.source_warehouse_code },
            {
              key: 'to',
              label: t('transfer.destination'),
              children: transfer.destination_warehouse_code,
            },
            { key: 'ref', label: t('doc.reference'), children: transfer.reference_no || '—' },
            { key: 'remarks', label: t('doc.remarks'), children: transfer.remarks || '—' },
          ]}
        />
        <Table<TransferLine>
          aria-label={t('txn.lines')}
          size="small"
          rowKey="id"
          columns={columns}
          dataSource={transfer.lines}
          pagination={false}
          scroll={{ x: 'max-content' }}
        />
        <div>
          <h3>{t('transfer.timeline')}</h3>
          <Timeline items={timeline} />
        </div>
        {can('audit.log.view') && (
          <AuditTrail objectType="inventory.stocktransfer" objectId={transfer.id} />
        )}
      </div>
      {dialog === 'receive' && (
        <ReceiveDialog transfer={transfer} onClose={() => setDialog(undefined)} />
      )}
      {dialog === 'resolve' && (
        <ResolveDialog transfer={transfer} onClose={() => setDialog(undefined)} />
      )}
    </>
  );
}
