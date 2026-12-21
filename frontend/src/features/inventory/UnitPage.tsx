import { PrintLabelsButton } from '@/features/identification/PrintLabelsButton';
import { Button, Descriptions, Table, Tabs, Tag } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router';
import { useStockQuery } from '@/api/inventory';
import type { Identifier, Unit, UnitMovement } from '@/api/inventory';
import type { Page } from '@/api/paged';
import { formatDateTime } from '@/components/datetime';
import { MoneyText } from '@/components/MoneyText';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { formatDelta, itemName, TxnLink } from './common';

/** One serialized unit (its OID): where it is, what it contains, its history and its identifiers. */
export default function UnitPage() {
  const { id = '' } = useParams();
  return <UnitView key={id} id={id} />;
}
export { UnitPage as Component };

function UnitView({ id }: { id: string }) {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const unit = useStockQuery<Unit>('unit', `/api/v1/units/${id}/`);

  if (unit.isLoading) return <LoadingState />;
  if (unit.isError || !unit.data)
    return (
      <ErrorState
        title={t('unit.errorTitle')}
        text={t('unit.errorText')}
        onRetry={() => void unit.refetch()}
      />
    );
  const row = unit.data;
  return (
    <>
      <PageHead
        title={row.oid}
        note={`${row.item_code} · ${itemName(row, lang)}`}
        actions={<PrintLabelsButton targets={[{ type: 'UNIT', id: row.id }]} />}
      />
      <div className="item-badges">
        <Tag color={row.in_stock ? 'success' : 'default'}>
          {t(row.in_stock ? 'unit.inStock' : 'unit.notInStock')}
        </Tag>
        <Tag>{t(`statuses.${row.status_code}`, row.status_code)}</Tag>
      </div>
      <div className="card">
        <Descriptions
          size="small"
          column={{ xs: 1, md: 2 }}
          bordered
          items={[
            {
              key: 'item',
              label: t('columns.item'),
              children: <Link to={`/items/${row.item}`}>{itemName(row, lang)}</Link>,
            },
            { key: 'serial', label: t('units.serial'), children: row.serial_no || '—' },
            { key: 'lot', label: t('columns.lot'), children: row.lot_no ?? '—' },
            {
              // The official place, from the ledger. A hardware detection below never changes it.
              key: 'place',
              label: t('unit.official'),
              children: (
                <span className="mono">
                  {[row.warehouse_code, row.location_code].filter(Boolean).join(' / ')}
                </span>
              ),
            },
            {
              key: 'seen',
              label: t('unit.detected'),
              children: row.last_detected_at
                ? `${formatDateTime(row.last_detected_at, lang)} (${row.last_detection_source})`
                : '—',
            },
            {
              key: 'parent',
              label: t('units.parent'),
              children:
                row.parent_unit && row.parent_oid ? (
                  <Link className="mono" to={`/stock/units/${row.parent_unit}`}>
                    {row.parent_oid}
                  </Link>
                ) : (
                  '—'
                ),
            },
            {
              key: 'cost',
              label: t('unit.cost'),
              children: <MoneyText value={row.acquired_cost} />,
            },
          ]}
        />
        <Tabs
          items={[
            { key: 'history', label: t('unit.history'), children: <History id={id} /> },
            { key: 'children', label: t('unit.children'), children: <Children id={id} /> },
            { key: 'ids', label: t('unit.identifiers'), children: <Identifiers id={id} /> },
          ]}
        />
      </div>
    </>
  );
}

function History({ id }: { id: string }) {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const [page, setPage] = useState(1);
  const rows = useStockQuery<Page<UnitMovement>>('unit-history', `/api/v1/units/${id}/history/`, {
    page,
    page_size: 25,
  });
  if (rows.isError)
    return <ErrorState title={t('unit.historyError')} onRetry={() => void rows.refetch()} />;
  return (
    <Table<UnitMovement>
      aria-label={t('unit.history')}
      size="small"
      rowKey="id"
      loading={rows.isLoading}
      dataSource={rows.data?.results ?? []}
      scroll={{ x: 'max-content' }}
      locale={{ emptyText: <EmptyState title={t('unit.noHistory')} /> }}
      pagination={{
        current: page,
        total: rows.data?.count ?? 0,
        pageSize: 25,
        showSizeChanger: false,
        hideOnSinglePage: true,
        onChange: setPage,
      }}
      columns={[
        {
          title: t('columns.posted'),
          key: 'at',
          render: (_, r) => formatDateTime(r.posted_at, lang),
        },
        {
          title: t('columns.number'),
          key: 'number',
          render: (_, r) => <TxnLink id={r.txn} number={r.number} />,
        },
        { title: t('columns.type'), key: 'type', render: (_, r) => t(`txnTypes.${r.txn_type}`) },
        {
          title: t('columns.place'),
          key: 'place',
          render: (_, r) => (
            <span className="mono">{`${r.warehouse_code} / ${r.location_code}`}</span>
          ),
        },
        {
          title: t('columns.status'),
          key: 'status',
          render: (_, r) => t(`statuses.${r.status_code}`, r.status_code),
        },
        {
          title: t('columns.qty'),
          key: 'qty',
          align: 'right',
          render: (_, r) => <span className="num">{formatDelta(r.qty_delta, lang)}</span>,
        },
      ]}
    />
  );
}

/** The units packed inside one unit; each can be opened to show what is inside it. */
function Children({ id }: { id: string }) {
  const { t, i18n } = useTranslation('inventory');
  const [open, setOpen] = useState<string[]>([]);
  // FUTURE(8.4): more than one page of direct children (a case with over 200 things in it).
  const rows = useStockQuery<Page<Unit>>('unit-children', `/api/v1/units/${id}/children/`, {
    page_size: 200,
  });
  if (rows.isLoading) return <LoadingState />;
  if (rows.isError)
    return <ErrorState title={t('unit.childrenError')} onRetry={() => void rows.refetch()} />;
  if (!rows.data?.results.length) return <EmptyState title={t('unit.noChildren')} />;
  return (
    <ul className="unit-tree">
      {rows.data.results.map((child) => (
        <li key={child.id}>
          <Button
            type="text"
            size="small"
            aria-expanded={open.includes(child.id)}
            aria-label={t('unit.expand', { oid: child.oid })}
            onClick={() =>
              setOpen((o) =>
                o.includes(child.id) ? o.filter((x) => x !== child.id) : [...o, child.id],
              )
            }
          >
            {open.includes(child.id) ? '−' : '+'}
          </Button>
          <Link className="mono" to={`/stock/units/${child.id}`}>
            {child.oid}
          </Link>{' '}
          {itemName(child, i18n.language)}
          {child.serial_no && <span className="muted"> · {child.serial_no}</span>}
          {open.includes(child.id) && <Children id={child.id} />}
        </li>
      ))}
    </ul>
  );
}

function Identifiers({ id }: { id: string }) {
  const { t } = useTranslation('inventory');
  const rows = useStockQuery<Page<Identifier>>('identifiers', '/api/v1/identifiers/', {
    target_type: 'UNIT',
    target_id: id,
    page_size: 100,
  });
  if (rows.isLoading) return <LoadingState />;
  if (rows.isError)
    return <ErrorState title={t('unit.identifiersError')} onRetry={() => void rows.refetch()} />;
  return (
    <Table<Identifier>
      aria-label={t('unit.identifiers')}
      size="small"
      rowKey="id"
      dataSource={rows.data?.results ?? []}
      pagination={false}
      scroll={{ x: 'max-content' }}
      locale={{ emptyText: <EmptyState title={t('unit.noIdentifiers')} /> }}
      columns={[
        { title: t('unit.technology'), key: 'tech', render: (_, r) => r.technology },
        {
          title: t('unit.value'),
          key: 'value',
          render: (_, r) => <span className="mono">{r.value}</span>,
        },
        {
          title: t('columns.status'),
          key: 'status',
          render: (_, r) => (
            <Tag color={r.is_active ? 'success' : 'default'}>
              {t(r.is_active ? 'status.active' : 'status.inactive', { ns: 'common' })}
            </Tag>
          ),
        },
      ]}
    />
  );
}
