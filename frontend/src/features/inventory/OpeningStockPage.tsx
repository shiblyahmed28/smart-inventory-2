import { formatDocNo } from '@/i18n/digits';
import { Alert, Button, Input, Space, message } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';
import { ApiError } from '@/api/client';
import { errorText } from '@/api/errors';
import { useIdempotencyKey } from '@/api/idempotency';
import { usePostOpening } from '@/api/opening';
import type { OpeningLineBody } from '@/api/opening';
import { useAllWarehouses } from '@/api/warehouses';
import { useCan } from '@/auth/useCan';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { WarehousePicker } from '@/components/WarehousePicker';
import { emptyLine, OpeningLineFields } from './OpeningLineFields';
import type { Line } from './OpeningLineFields';

const ready = (line: Line) => Boolean(line.item && line.location && /[1-9]/.test(line.qty));

const body = (line: Line): OpeningLineBody => ({
  item: line.item as string,
  location: line.location as string,
  qty: line.qty,
  ...(line.uom && { uom: line.uom }),
  ...(line.unit_cost && { unit_cost: line.unit_cost }),
  ...(line.lot_no && { lot_no: line.lot_no }),
  ...(line.mfg_date && { mfg_date: line.mfg_date }),
  ...(line.expiry_date && { expiry_date: line.expiry_date }),
  ...(line.serial_no && { serial_no: line.serial_no }),
  ...(line.pool && { pool: line.pool }),
  ...(line.grade && { grade: line.grade }),
});

/** Opening stock by hand: the lines of one warehouse, posted as one transaction. */
export function OpeningStockPage() {
  const { t, i18n } = useTranslation('inventory');
  const can = useCan();
  const navigate = useNavigate();
  const warehouses = useAllWarehouses();
  const post = usePostOpening();
  const { key, renew } = useIdempotencyKey();
  const [warehouse, setWarehouse] = useState<string | null>(null);
  const [remarks, setRemarks] = useState('');
  const [lines, setLines] = useState<Line[]>(() => [emptyLine()]);
  const [failure, setFailure] = useState<{ text: string; lines: Record<number, string> }>();

  // anything edited makes it another request
  const edited = () => {
    renew();
    setFailure(undefined);
  };
  const change = (id: string, part: Partial<Line>) => {
    edited();
    setLines((all) => all.map((l) => (l.id === id ? { ...l, ...part } : l)));
  };

  const send = () => {
    if (!warehouse) return;
    setFailure(undefined);
    post.mutate(
      { body: { warehouse, remarks, lines: lines.map(body) }, key: key() },
      {
        onSuccess: (txn) => {
          renew();
          void message.success(t('openingStock.posted', { number: formatDocNo(txn.number) }));
          if (can('inventory.stock.view', warehouse)) navigate(`/stock/transactions/${txn.id}`);
          else setLines([emptyLine()]);
        },
        onError: (error) => {
          if (!(error instanceof ApiError))
            return setFailure({ text: errorText(error), lines: {} });
          const byLine: Record<number, string> = {};
          for (const d of error.details ?? []) {
            const found = /^lines\[(\d+)\]/.exec(String(d.field ?? ''));
            if (found) {
              byLine[Number(found[1])] =
                i18n.language === 'bn' ? error.localized('bn') : String(d.message ?? '');
            }
          }
          setFailure({ text: error.localized(i18n.language), lines: byLine });
        },
      },
    );
  };

  const head = <PageHead title={t('openingStock.title')} note={t('openingStock.note')} />;
  if (warehouses.isLoading)
    return (
      <>
        {head}
        <LoadingState />
      </>
    );
  if (warehouses.isError)
    return (
      <>
        {head}
        <ErrorState title={t('openingStock.loadError')} onRetry={() => void warehouses.refetch()} />
      </>
    );
  if ((warehouses.data?.results ?? []).length === 0)
    return (
      <>
        {head}
        <div className="card">
          <EmptyState
            title={t('openingStock.noWarehouse')}
            text={t('openingStock.noWarehouseText')}
          />
        </div>
      </>
    );

  return (
    <>
      {head}
      <div className="card stack">
        {can('imports.job.run') && (
          <div>
            <Link to="/admin/imports?entity=OPENING_STOCK">
              <Button>{t('openingStock.import')}</Button>
            </Link>
          </div>
        )}
        <div className="import-options">
          <div>
            <label htmlFor="opening-warehouse">{t('openingStock.warehouse')}</label>
            <div>
              <WarehousePicker
                id="opening-warehouse"
                value={warehouse}
                onChange={(id: string | null) => {
                  edited();
                  setWarehouse(id);
                  // the places belong to the warehouse
                  setLines((all) => all.map((l) => ({ ...l, location: null })));
                }}
              />
            </div>
          </div>
          <div>
            <label htmlFor="opening-remarks">{t('openingStock.remarks')}</label>
            <Input
              id="opening-remarks"
              maxLength={255}
              value={remarks}
              onChange={(e) => {
                edited();
                setRemarks(e.target.value);
              }}
            />
          </div>
        </div>
        {lines.map((line, index) => (
          <OpeningLineFields
            key={line.id}
            line={line}
            number={index + 1}
            warehouse={warehouse ?? undefined}
            error={failure?.lines[index]}
            onChange={(part) => change(line.id, part)}
            onRemove={
              lines.length > 1
                ? () => {
                    edited();
                    setLines((all) => all.filter((l) => l.id !== line.id));
                  }
                : undefined
            }
          />
        ))}
        {failure && <Alert type="error" showIcon title={failure.text} />}
        <Space wrap>
          <Button
            onClick={() => {
              edited();
              setLines((all) => [...all, emptyLine()]);
            }}
          >
            {t('openingStock.add')}
          </Button>
          <Button
            type="primary"
            loading={post.isPending}
            disabled={!warehouse || !lines.every(ready)}
            onClick={send}
          >
            {t('openingStock.post')}
          </Button>
        </Space>
        <div className="muted">{t('openingStock.hint')}</div>
      </div>
    </>
  );
}
export { OpeningStockPage as Component };
