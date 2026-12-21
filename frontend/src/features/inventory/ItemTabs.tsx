import { Table } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useStockQuery } from '@/api/inventory';
import type { BinCard, BinCardLine, StockRow, StockTotals } from '@/api/inventory';
import type { Page } from '@/api/paged';
import { formatDateTime } from '@/components/datetime';
import { MoneyText, QtyText } from '@/components/MoneyText';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { WarehousePicker } from '@/components/WarehousePicker';
import { itemName, TxnLink } from './common';
import { heldIn } from './dimensions';
import { useDimensions } from '@/api/pools';
import { DateFilter } from './filters';
import { MovementList } from './MovementTable';

/** The stock of one item, per location, lot and status, with its total. */
export function ItemStockTab({ itemId }: { itemId: string }) {
  return <StockTable filter={{ item: itemId }} />;
}

/** The stock of one item or of one warehouse, row by row, with its total. */
export function StockTable({ filter }: { filter: { item: string } | { warehouse: string } }) {
  const { t, i18n } = useTranslation('inventory');
  const dims = useDimensions();
  const [page, setPage] = useState(1);
  const stock = useStockQuery<Page<StockRow> & { totals: StockTotals }>('stock', '/api/v1/stock/', {
    ...filter,
    page,
    page_size: 25,
  });
  if (stock.isLoading) return <LoadingState />;
  if (stock.isError || !stock.data)
    return <ErrorState title={t('stock.error')} onRetry={() => void stock.refetch()} />;
  const { results, totals, count } = stock.data;
  if (results.length === 0)
    return <EmptyState title={t('stock.itemEmpty')} text={t('stock.emptyText')} />;
  return (
    <Table<StockRow>
      aria-label={t('stock.title')}
      size="small"
      rowKey={(r) => `${r.location}:${r.lot ?? ''}:${r.status}:${r.pool}:${r.grade}`}
      dataSource={results}
      scroll={{ x: 'max-content' }}
      pagination={{
        current: page,
        total: count,
        pageSize: 25,
        showSizeChanger: false,
        hideOnSinglePage: true,
        onChange: setPage,
      }}
      columns={[
        ...('warehouse' in filter
          ? [
              {
                title: t('columns.item'),
                key: 'item',
                render: (_: unknown, r: StockRow) => (
                  <>
                    <span className="mono">{r.item_code}</span> {itemName(r, i18n.language)}
                  </>
                ),
              },
            ]
          : []),
        {
          title: t('columns.place'),
          key: 'place',
          render: (_, r) => (
            <span className="mono">{`${r.warehouse_code} / ${r.location_code}${heldIn(r, dims)}`}</span>
          ),
        },
        { title: t('columns.lot'), key: 'lot', render: (_, r) => r.lot_no ?? '—' },
        {
          title: t('columns.status'),
          key: 'status',
          render: (_, r) => t(`statuses.${r.status_code}`, r.status_code),
        },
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
      ]}
      summary={() => (
        <Table.Summary.Row>
          <Table.Summary.Cell index={0} colSpan={'warehouse' in filter ? 4 : 3}>
            <b>{t('stock.totals')}</b>
          </Table.Summary.Cell>
          <Table.Summary.Cell index={3 + ('warehouse' in filter ? 1 : 0)} align="right">
            <QtyText value={totals.on_hand} />
          </Table.Summary.Cell>
          <Table.Summary.Cell index={4 + ('warehouse' in filter ? 1 : 0)} align="right">
            <QtyText value={totals.reserved} />
          </Table.Summary.Cell>
          <Table.Summary.Cell index={5 + ('warehouse' in filter ? 1 : 0)} align="right">
            <QtyText value={totals.available} />
          </Table.Summary.Cell>
          <Table.Summary.Cell index={6 + ('warehouse' in filter ? 1 : 0)} />
          <Table.Summary.Cell index={7 + ('warehouse' in filter ? 1 : 0)} align="right">
            <MoneyText value={totals.value} />
          </Table.Summary.Cell>
        </Table.Summary.Row>
      )}
    />
  );
}

/** The item's movements; with a warehouse chosen, its bin card there (in, out, running balance). */
export function ItemLedgerTab({ itemId }: { itemId: string }) {
  const { t } = useTranslation('inventory');
  const [warehouse, setWarehouse] = useState<string>();
  return (
    <>
      <div className="filter-bar">
        <div className="filter-wide">
          <WarehousePicker
            value={warehouse}
            onChange={(v: string | null) => setWarehouse(v ?? undefined)}
            activeOnly={false}
            placeholder={t('binCard.choose')}
          />
        </div>
        <Link to={`/stock/ledger?item=${itemId}`}>{t('binCard.openLedger')}</Link>
      </div>
      {warehouse ? (
        <BinCardView key={warehouse} itemId={itemId} warehouse={warehouse} />
      ) : (
        <MovementList params={{ item: itemId }} hidden={['item']} />
      )}
    </>
  );
}

function BinCardView({ itemId, warehouse }: { itemId: string; warehouse: string }) {
  const { t, i18n } = useTranslation('inventory');
  const [page, setPage] = useState(1);
  const [from, setFrom] = useState<string>();
  const [to, setTo] = useState<string>();
  const card = useStockQuery<BinCard>('bin-card', `/api/v1/items/${itemId}/bin-card/`, {
    warehouse,
    date_from: from,
    date_to: to,
    page,
    page_size: 25,
  });
  return (
    <>
      <div className="filter-bar">
        <DateFilter
          label={t('ledger.from')}
          value={from}
          onChange={(v) => {
            setFrom(v);
            setPage(1);
          }}
        />
        <DateFilter
          label={t('ledger.to')}
          value={to}
          onChange={(v) => {
            setTo(v);
            setPage(1);
          }}
        />
      </div>
      {card.isLoading ? (
        <LoadingState />
      ) : card.isError || !card.data ? (
        <ErrorState title={t('binCard.error')} onRetry={() => void card.refetch()} />
      ) : (
        <>
          <p>
            {t('binCard.opening')}:{' '}
            <QtyText value={card.data.opening_balance} uom={card.data.uom_code} /> ·{' '}
            {t('binCard.closing')}:{' '}
            <QtyText value={card.data.closing_balance} uom={card.data.uom_code} />{' '}
            {card.data.uom_code}
          </p>
          <Table<BinCardLine>
            aria-label={t('binCard.title')}
            size="small"
            rowKey={(r) => r.txn}
            dataSource={card.data.results}
            scroll={{ x: 'max-content' }}
            locale={{ emptyText: <EmptyState title={t('ledger.empty')} /> }}
            pagination={{
              current: page,
              total: card.data.count,
              pageSize: 25,
              showSizeChanger: false,
              hideOnSinglePage: true,
              onChange: setPage,
            }}
            columns={[
              {
                title: t('columns.posted'),
                key: 'at',
                render: (_, r) => formatDateTime(r.posted_at, i18n.language),
              },
              {
                title: t('columns.number'),
                key: 'number',
                render: (_, r) => <TxnLink id={r.txn} number={r.number} />,
              },
              {
                title: t('columns.type'),
                key: 'type',
                render: (_, r) => t(`txnTypes.${r.txn_type}`),
              },
              {
                title: t('binCard.in'),
                key: 'in',
                align: 'right',
                render: (_, r) => <QtyText value={r.qty_in} uom={card.data.uom_code} />,
              },
              {
                title: t('binCard.out'),
                key: 'out',
                align: 'right',
                render: (_, r) => <QtyText value={r.qty_out} uom={card.data.uom_code} />,
              },
              {
                title: t('binCard.balance'),
                key: 'balance',
                align: 'right',
                render: (_, r) => <QtyText value={r.balance} uom={card.data.uom_code} />,
              },
            ]}
          />
        </>
      )}
    </>
  );
}
