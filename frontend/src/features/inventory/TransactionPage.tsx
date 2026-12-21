import { useDimensions } from '@/api/pools';
import { dimensionColumns } from './dimensions';
import { Alert, App as AntApp, Button, Descriptions, Table, Tabs, Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router';
import { ApiError } from '@/api/errors';
import { useIdempotencyKey } from '@/api/idempotency';
import { useReverseTransaction, useStockQuery } from '@/api/inventory';
import type { TransactionDetail, TransactionLine } from '@/api/inventory';
import { useCan } from '@/auth/useCan';
import { AuditTrail } from '@/components/AuditTrail';
import { ConfirmDangerous } from '@/components/ConfirmDangerous';
import { formatDateTime } from '@/components/datetime';
import { MoneyText, QtyText } from '@/components/MoneyText';
import { PageHead } from '@/components/PageHead';
import { ErrorState, LoadingState } from '@/components/states';
import { localizeDigits, formatDocNo } from '@/i18n/digits';
import { itemName, TxnLink } from './common';
import { useMovementColumns } from './MovementTable';

/** A posted transaction: header, lines, ledger movements, audit history, and reversal. */
export default function TransactionPage() {
  const { id = '' } = useParams();
  const { t, i18n } = useTranslation('inventory');
  const dims = useDimensions();
  const lang = i18n.language;
  const can = useCan();
  const txn = useStockQuery<TransactionDetail>('transaction', `/api/v1/transactions/${id}/`);
  const movementColumns = useMovementColumns(['posted', 'number', 'type', 'by']);

  if (txn.isLoading) return <LoadingState />;
  if (txn.isError || !txn.data)
    return (
      <ErrorState
        title={t('txn.errorTitle')}
        text={t('txn.errorText')}
        onRetry={() => void txn.refetch()}
      />
    );
  const row = txn.data;
  const counterparty =
    (lang === 'bn' && row.counterparty_name_bn) || row.counterparty_name_en || '—';

  const lineColumns: TableColumnsType<TransactionLine> = [
    { title: '#', key: 'no', render: (_, l) => localizeDigits(l.line_no, lang) },
    {
      title: t('columns.item'),
      key: 'item',
      render: (_, l) => (
        <>
          <span className="mono">{l.item_code}</span> {itemName(l, lang)}
          {l.oid && (
            <>
              {' · '}
              <Link className="mono" to={`/stock/units/${l.unit}`}>
                {l.oid}
              </Link>
            </>
          )}
          {l.cascaded && <Tag>{t('txn.cascaded')}</Tag>}
        </>
      ),
    },
    { title: t('columns.lot'), key: 'lot', render: (_, l) => l.lot_no ?? '—' },
    ...dimensionColumns(row.lines, dims, t),
    {
      title: t('columns.qty'),
      key: 'qty',
      align: 'right',
      render: (_, l) => (
        <>
          <QtyText value={l.qty} uom={l.uom_code} /> {l.uom_code}
        </>
      ),
    },
    {
      title: t('txn.from'),
      key: 'from',
      render: (_, l) => <Place code={l.from_location_code} status={l.from_status_code} />,
    },
    {
      title: t('txn.to'),
      key: 'to',
      render: (_, l) => <Place code={l.to_location_code} status={l.to_status_code} />,
    },
  ];

  return (
    <>
      <PageHead
        title={formatDocNo(row.number)}
        note={t(`txnTypes.${row.txn_type}`)}
        actions={
          can('inventory.transaction.reverse', row.warehouse) &&
          row.state === 'POSTED' &&
          row.txn_type !== 'REVERSAL' && <Reverse txn={row} />
        }
      />
      <div className="item-badges">
        <Tag color={row.state === 'POSTED' ? 'success' : 'default'}>{t(`states.${row.state}`)}</Tag>
      </div>
      {row.reversed_by && row.reversed_by_number && (
        <Alert
          type="warning"
          showIcon
          title={
            <>
              {t('txn.reversedBy')} <TxnLink id={row.reversed_by} number={row.reversed_by_number} />
            </>
          }
        />
      )}
      <div className="card">
        <Descriptions
          size="small"
          column={{ xs: 1, md: 2 }}
          bordered
          items={[
            {
              key: 'wh',
              label: t('columns.warehouse'),
              children: <span className="mono">{row.warehouse_code}</span>,
            },
            {
              key: 'at',
              label: t('columns.posted'),
              children: formatDateTime(row.posted_at, lang),
            },
            { key: 'by', label: t('columns.by'), children: row.posted_by_name ?? '—' },
            { key: 'party', label: t('txn.counterparty'), children: counterparty },
            {
              key: 'reason',
              label: t('txn.reason'),
              children: row.reason_code ? t(`reasons.${row.reason_code}`, row.reason_code) : '—',
            },
            {
              key: 'value',
              label: t('txn.totalValue'),
              children: <MoneyText value={row.total_value} />,
            },
            ...(row.reverses && row.reverses_number
              ? [
                  {
                    key: 'rev',
                    label: t('txn.reverses'),
                    children: <TxnLink id={row.reverses} number={row.reverses_number} />,
                  },
                ]
              : []),
            { key: 'remarks', label: t('txn.remarks'), span: 2, children: row.remarks || '—' },
          ]}
        />
        <Tabs
          items={[
            {
              key: 'lines',
              label: t('txn.lines'),
              children: (
                <Table<TransactionLine>
                  aria-label={t('txn.lines')}
                  size="small"
                  rowKey="id"
                  columns={lineColumns}
                  dataSource={row.lines}
                  pagination={false}
                  scroll={{ x: 'max-content' }}
                />
              ),
            },
            {
              key: 'movements',
              label: t('txn.movements'),
              children: (
                <Table
                  aria-label={t('txn.movements')}
                  size="small"
                  rowKey="id"
                  columns={movementColumns}
                  dataSource={row.movements}
                  pagination={false}
                  scroll={{ x: 'max-content' }}
                />
              ),
            },
            ...(can('audit.log.view')
              ? [
                  {
                    key: 'audit',
                    label: t('txn.audit'),
                    children: (
                      <AuditTrail objectType="inventory.inventorytransaction" objectId={row.id} />
                    ),
                  },
                ]
              : []),
          ]}
        />
      </div>
    </>
  );

  function Place({ code, status }: { code: string | null; status: string | null }) {
    return code ? (
      <>
        <span className="mono">{code}</span>
        {status && <div className="muted">{t(`statuses.${status}`, status)}</div>}
      </>
    ) : (
      '—'
    );
  }
}
export { TransactionPage as Component };

export function Reverse({ txn }: { txn: TransactionDetail }) {
  const { t } = useTranslation('inventory');
  const { message } = AntApp.useApp();
  const [open, setOpen] = useState(false);
  const reverse = useReverseTransaction(txn.id);
  const idempotency = useIdempotencyKey();
  return (
    <>
      <Button
        danger
        onClick={() => {
          idempotency.renew();
          setOpen(true);
        }}
      >
        {t('reverse.action')}
      </Button>
      <ConfirmDangerous
        open={open}
        title={t('reverse.title', { number: formatDocNo(txn.number) })}
        text={t('reverse.text')}
        reasonLabel={t('reverse.reason')}
        confirmWord={txn.number}
        okText={t('reverse.action')}
        loading={reverse.isPending}
        onCancel={() => setOpen(false)}
        onConfirm={(reason) =>
          reverse.mutate(
            { reason, key: idempotency.key() },
            {
              onSuccess: (done) => {
                setOpen(false);
                void message.success(t('reverse.done', { number: formatDocNo(done.number) }));
                done.warnings.forEach(
                  (warning) => void message.warning(t(`warnings.${warning}`, warning)),
                );
              },
              // an API refusal is final for this key; a lost connection is retried with the same one
              onError: (error) => {
                if (error instanceof ApiError && error.status > 0) idempotency.renew();
              },
            },
          )
        }
      />
    </>
  );
}
