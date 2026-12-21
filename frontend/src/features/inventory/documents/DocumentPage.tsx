import { PrintLabelsButton } from '@/features/identification/PrintLabelsButton';
import { labelTargets } from './lines';
import { Alert, Button, Descriptions, Space, Table, Tabs, Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation, useParams } from 'react-router';
import { useDocument } from '@/api/documents';
import type { DocKind, DocumentDetail, DocumentLine } from '@/api/documents';
import { useStockQuery } from '@/api/inventory';
import type { TransactionDetail } from '@/api/inventory';
import { useDimensions } from '@/api/pools';
import { useCan } from '@/auth/useCan';
import { ApprovalTimeline } from '@/components/ApprovalTimeline';
import { AttachmentList } from '@/components/AttachmentList';
import { AuditTrail } from '@/components/AuditTrail';
import { formatDateTime } from '@/components/datetime';
import { MoneyText, QtyText } from '@/components/MoneyText';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { ApiError } from '@/api/client';
import { localizeDigits, formatDocNo } from '@/i18n/digits';
import { itemName } from '../common';
import { dimensionColumns } from '../dimensions';
import { useMovementColumns } from '../MovementTable';
import { Reverse } from '../TransactionPage';
import { KINDS } from './config';
import type { KindConfig } from './config';
import { DocumentForm } from './DocumentForm';
import type { Failure } from './DocumentForm';
import { InspectModal } from './InspectModal';

const useKind = (): KindConfig =>
  KINDS[useLocation().pathname.split('/')[1] as DocKind] ?? KINDS['stock-in'];

/** A new document, a draft being changed, or a posted or cancelled one to read. */
export default function DocumentPage() {
  const config = useKind();
  const { id } = useParams();
  const { t } = useTranslation('inventory');
  const can = useCan();
  const state = useLocation().state as Failure | null;
  const found = useDocument(config.kind, id);
  const title = t(`doc.titles.${config.kind}`);

  if (!id) {
    return (
      <>
        <PageHead title={t(`doc.new.${config.kind}`)} note={t(`doc.notes.${config.kind}`)} />
        {can(config.permission) ? (
          <DocumentForm config={config} />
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
      <ErrorState title={t('doc.notFound')} />
    ) : (
      <ErrorState title={t('doc.loadError')} onRetry={() => void found.refetch()} />
    );
  const document = found.data;
  if (document.state === 'DRAFT' && can(config.permission, document.warehouse)) {
    return (
      <>
        <PageHead title={`${title}: ${t('states.DRAFT')}`} note={t(`doc.notes.${config.kind}`)} />
        <DocumentForm
          key={document.id}
          config={config}
          document={document}
          initialFailure={state ?? undefined}
        />
        {config.kind === 'adjustments' && <Approvals document={document} />}
        <div className="card">
          <h3>{t('doc.attachments')}</h3>
          <AttachmentList ownerType="inventory.stockdocument" ownerId={document.id} />
        </div>
      </>
    );
  }
  return <ReadOnly config={config} document={document} />;
}
export { DocumentPage as Component };

const Approvals = ({ document }: { document: DocumentDetail }) => (
  <ApprovalTimeline
    documentType="adjustment"
    documentId={document.id}
    warehouse={document.warehouse}
    version={document.version}
    isDraft={document.state === 'DRAFT'}
    submitPermission="inventory.adjustment.post"
  />
);

function ReadOnly({ config, document }: { config: KindConfig; document: DocumentDetail }) {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const can = useCan();
  const [inspecting, setInspecting] = useState(false);
  const dims = useDimensions();
  const txn = useStockQuery<TransactionDetail>(
    'transaction',
    `/api/v1/transactions/${document.transaction}/`,
    {},
    Boolean(document.transaction),
  );
  const movementColumns = useMovementColumns(['posted', 'number', 'type', 'by']);
  const waits =
    config.kind === 'returns' &&
    !document.reversed &&
    document.lines.some((l) => l.waiting && /[1-9]/.test(l.waiting));
  const localized = (en: string | null, bn: string | null) => (lang === 'bn' && bn) || en || '—';

  const columns: TableColumnsType<DocumentLine> = [
    { title: '#', key: 'no', render: (_, l) => localizeDigits(l.line_no, lang) },
    {
      title: t('columns.item'),
      key: 'item',
      render: (_, l) => (
        <>
          <span className="mono">{l.item_code}</span> {itemName(l, lang)}
          {l.oid && <span className="mono"> · {l.oid}</span>}
          {l.serial_no && <span className="muted"> · {l.serial_no}</span>}
        </>
      ),
    },
    { title: t('columns.lot'), key: 'lot', render: (_, l) => l.lot_number || '—' },
    ...dimensionColumns(document.lines, dims, t),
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
      title: t('doc.location'),
      key: 'location',
      render: (_, l) => <span className="mono">{l.location_code ?? '—'}</span>,
    },
    {
      title: t('columns.status'),
      key: 'status',
      render: (_, l) =>
        [l.status_code, l.to_status_code]
          .filter(Boolean)
          .map((c) => t(`statuses.${c}`, c as string))
          .join(' → ') || '—',
    },
    ...(config.kind === 'returns' && document.state === 'POSTED'
      ? [
          {
            title: t('inspect.column'),
            key: 'waiting',
            align: 'right' as const,
            render: (_: unknown, l: DocumentLine) =>
              l.waiting ? <QtyText value={l.waiting} uom={l.uom_code} /> : '—',
          },
        ]
      : []),
  ];

  const items = [
    { key: 'wh', label: t('columns.warehouse'), children: document.warehouse_code },
    {
      key: 'at',
      label: t('columns.posted'),
      children: document.posted_at ? formatDateTime(document.posted_at, lang) : '—',
    },
    { key: 'by', label: t('doc.createdBy'), children: document.created_by_name ?? '—' },
    ...(config.supplier
      ? [
          {
            key: 'supplier',
            label: t('doc.supplier'),
            children: localized(document.supplier_name_en, document.supplier_name_bn),
          },
        ]
      : []),
    ...(config.party !== 'none'
      ? [
          {
            key: 'party',
            label: t(`doc.party.${config.kind}`),
            children: localized(document.counterparty_name_en, document.counterparty_name_bn),
          },
        ]
      : []),
    ...(config.reason
      ? [
          {
            key: 'reason',
            label: t('doc.reason'),
            children: t(`reasons.${document.reason_code}`, document.reason_code),
          },
        ]
      : []),
    ...(config.reference
      ? [{ key: 'ref', label: t('doc.reference'), children: document.reference_no || '—' }]
      : []),
    ...(config.purpose
      ? [{ key: 'purpose', label: t('doc.purpose'), children: document.purpose || '—' }]
      : []),
    {
      key: 'value',
      label: t('txn.totalValue'),
      children: <MoneyText value={document.total_value} />,
    },
    { key: 'remarks', label: t('doc.remarks'), children: document.remarks || '—' },
  ];

  return (
    <>
      <PageHead
        title={formatDocNo(document.number) || t(`doc.titles.${config.kind}`)}
        note={t(`doc.titles.${config.kind}`)}
        actions={
          <Space wrap className="no-print">
            {waits && can(config.permission, document.warehouse) && (
              <Button type="primary" onClick={() => setInspecting(true)}>
                {t('inspect.action')}
              </Button>
            )}
            {config.kind === 'stock-in' && document.state === 'POSTED' && !document.reversed && (
              <PrintLabelsButton targets={labelTargets(document.lines)} />
            )}
            {/* FUTURE(13.3): print templates replace the browser print of this page */}
            <Button onClick={() => window.print()}>{t('doc.print')}</Button>
            {txn.data &&
              txn.data.state === 'POSTED' &&
              can('inventory.transaction.reverse', document.warehouse) && (
                <Reverse txn={txn.data} />
              )}
          </Space>
        }
      />
      <div className="item-badges">
        <Tag color={document.state === 'POSTED' && !document.reversed ? 'success' : 'default'}>
          {document.reversed ? t('states.REVERSED') : t(`states.${document.state}`)}
        </Tag>
      </div>
      {document.reversed && <Alert type="warning" showIcon title={t('doc.reversed')} />}
      {config.kind === 'adjustments' && <Approvals document={document} />}
      <div className="card">
        <Descriptions size="small" column={{ xs: 1, md: 2 }} bordered items={items} />
        <Tabs
          items={[
            {
              key: 'lines',
              label: t('txn.lines'),
              children: (
                <Table<DocumentLine>
                  aria-label={t('txn.lines')}
                  size="small"
                  rowKey="id"
                  columns={columns}
                  dataSource={document.lines}
                  pagination={false}
                  scroll={{ x: 'max-content' }}
                />
              ),
            },
            ...(document.transaction
              ? [
                  {
                    key: 'movements',
                    label: t('txn.movements'),
                    children: txn.isError ? (
                      <ErrorState title={t('doc.loadError')} onRetry={() => void txn.refetch()} />
                    ) : (
                      <>
                        <Link className="mono" to={`/stock/transactions/${document.transaction}`}>
                          {formatDocNo(document.number)}
                        </Link>
                        <Table
                          aria-label={t('txn.movements')}
                          size="small"
                          rowKey="id"
                          loading={txn.isLoading}
                          columns={movementColumns}
                          dataSource={txn.data?.movements ?? []}
                          pagination={false}
                          scroll={{ x: 'max-content' }}
                        />
                      </>
                    ),
                  },
                ]
              : []),
            {
              key: 'attachments',
              label: t('doc.attachments'),
              children: (
                <AttachmentList ownerType="inventory.stockdocument" ownerId={document.id} />
              ),
            },
            ...(can('audit.log.view')
              ? [
                  {
                    key: 'audit',
                    label: t('txn.audit'),
                    children: (
                      <AuditTrail objectType="inventory.stockdocument" objectId={document.id} />
                    ),
                  },
                ]
              : []),
          ]}
        />
      </div>
      {inspecting && <InspectModal document={document} onClose={() => setInspecting(false)} />}
    </>
  );
}
