import { Button, Tag } from 'antd';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { useStockQuery } from '@/api/inventory';
import { ExportButton } from '@/components/ExportButton';
import { PageHead } from '@/components/PageHead';
import { WarehousePicker } from '@/components/WarehousePicker';
import { StockNav } from './common';
import { DateFilter, TypeFilter } from './filters';
import { MovementList } from './MovementTable';

const KEYS = ['warehouse', 'txn_type', 'date_from', 'date_to', 'item', 'lot', 'unit'] as const;
type Key = (typeof KEYS)[number];

/** The filters only a link sets: which record to name, and by which field. */
const LINKED = [
  ['item', '/api/v1/items/', 'sku'],
  ['lot', '/api/v1/lots/', 'lot_no'],
  ['unit', '/api/v1/units/', 'oid'],
] as const;

function LinkedFilter(props: {
  name: 'item' | 'lot' | 'unit';
  path: string;
  field: string;
  onClose: () => void;
}) {
  const { t } = useTranslation('inventory');
  const row = useStockQuery<Record<string, string>>('linked-filter', props.path);
  return (
    <Tag closable onClose={props.onClose}>
      {t(`ledger.only.${props.name}`, { name: row.data?.[props.field] ?? '…' })}
    </Tag>
  );
}

/** The ledger viewer. The filters live in the address, so a lot or unit page can link straight to its movements. */
export default function LedgerPage() {
  const { t } = useTranslation('inventory');
  const [search, setSearch] = useSearchParams();
  const params = Object.fromEntries(KEYS.map((k) => [k, search.get(k) ?? undefined]));
  const set = (key: Key, value: string | undefined) =>
    setSearch(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  return (
    <>
      <PageHead
        title={t('ledger.title')}
        note={t('ledger.note')}
        actions={
          <ExportButton
            report="movement_register"
            filters={{
              warehouses: params.warehouse ? [params.warehouse] : undefined,
              date_from: params.date_from,
              date_to: params.date_to,
            }}
            blocked={
              params.txn_type || params.item || params.lot || params.unit
                ? t('report.blockedFilters', { ns: 'analytics' })
                : undefined
            }
          />
        }
      />
      <StockNav />
      <div className="card">
        <div className="filter-bar" role="search">
          <div className="filter-wide">
            <WarehousePicker
              value={params.warehouse}
              onChange={(v: string | null) => set('warehouse', v ?? undefined)}
              activeOnly={false}
            />
          </div>
          <TypeFilter value={params.txn_type} onChange={(v) => set('txn_type', v)} />
          <DateFilter
            label={t('ledger.from')}
            value={params.date_from}
            onChange={(v) => set('date_from', v)}
          />
          <DateFilter
            label={t('ledger.to')}
            value={params.date_to}
            onChange={(v) => set('date_to', v)}
          />
          <Button onClick={() => setSearch({}, { replace: true })}>
            {t('table.resetFilters', { ns: 'common' })}
          </Button>
        </div>
        <div className="item-badges">
          {LINKED.map(([key, path, field]) => {
            const id = params[key];
            return id ? (
              <LinkedFilter
                key={key}
                name={key}
                path={`${path}${id}/`}
                field={field}
                onClose={() => set(key, undefined)}
              />
            ) : null;
          })}
        </div>
        <MovementList params={params} />
      </div>
    </>
  );
}
export { LedgerPage as Component };
