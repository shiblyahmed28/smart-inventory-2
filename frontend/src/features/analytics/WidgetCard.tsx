import { Button, Tag } from 'antd';
import { lazy, Suspense, useMemo } from 'react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useWidgetData } from '@/api/analytics';
import type { WidgetData, WidgetInfo } from '@/api/analytics';
import { formatDateTime } from '@/components/datetime';
import { MoneyText, QtyText } from '@/components/MoneyText';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { formatMoney } from '@/i18n/decimal';
import { localizeDigits, formatDocNo } from '@/i18n/digits';
import { useTheme } from '@/theme/ThemeProvider';
import { bars, ISSUES, RECEIPTS, STOCK } from './chartOptions';

const EChart = lazy(() => import('./EChart'));

const CROSS = '✕';
const MONEY = ['stock_value'];
const WARNING = ['low_stock_count', 'critical_count', 'near_expiry', 'held_back'];
const LINKS: Record<string, string> = {
  low_stock: '/reorder-events',
  low_stock_count: '/reorder-events',
};

export interface CardFilters {
  date_from?: string;
  warehouse?: string[];
  category?: string;
}

function pick(
  filters: CardFilters,
  params: string[],
): Record<string, string | string[] | undefined> {
  return {
    date_from: params.includes('date_from') ? filters.date_from : undefined,
    warehouse: params.includes('warehouse') ? filters.warehouse : undefined,
    category: params.includes('category') ? filters.category : undefined,
  };
}

export function WidgetCard({
  widget,
  filters,
  extra,
}: {
  widget: WidgetInfo;
  filters: CardFilters;
  extra?: ReactNode;
}) {
  const { t, i18n } = useTranslation('analytics');
  const found = useWidgetData(widget.code, pick(filters, widget.params));
  const title = i18n.language === 'bn' ? widget.title_bn : widget.title_en;
  const link = LINKS[widget.code];
  return (
    <section className="card widget" aria-label={title} data-widget={widget.code}>
      <header className="widget-head">
        <h2 className="widget-title">{title}</h2>
        {extra ??
          (link && (
            <Link to={link} className="widget-link">
              {t('viewAll')}
            </Link>
          ))}
      </header>
      <div className="widget-body">
        {found.isPending && <LoadingState />}
        {found.isError && (
          <ErrorState title={t('cardError')} onRetry={() => void found.refetch()} />
        )}
        {found.isSuccess && <Content code={widget.code} title={title} data={found.data.data} />}
      </div>
    </section>
  );
}

function Content({ code, title, data }: { code: string; title: string; data: WidgetData }) {
  const { t, i18n } = useTranslation('analytics');
  const { tokens } = useTheme();
  const lang = i18n.language;
  const name = (row: Record<string, unknown>) =>
    String((lang === 'bn' && row.name_bn) || row.name_en || row.code);

  const option = useMemo(() => {
    if (data.points) {
      const money = code === 'value_trend';
      const month = data.bucket === 'month';
      return bars(
        tokens,
        lang,
        data.points.map((p) =>
          localizeDigits(
            month ? p.date.slice(0, 7) : `${p.date.slice(8)}/${p.date.slice(5, 7)}`,
            lang,
          ),
        ),
        [
          {
            name: t('receipts'),
            colour: RECEIPTS,
            data: data.points.map((p) => Number(p.receipts)),
          },
          { name: t('issues'), colour: ISSUES, data: data.points.map((p) => Number(p.issues)) },
        ],
        { money },
      );
    }
    const rows = data.rows ?? [];
    if (code === 'abc_split') {
      return bars(
        tokens,
        lang,
        rows.map((r) => String(r.class)),
        [{ name: t('value'), colour: STOCK, data: rows.map((r) => Number(r.value)) }],
        { money: true },
      );
    }
    if (code === 'stock_by_warehouse' || code === 'stock_by_category') {
      // value where it may be shown, else how many items
      const money = rows.every((r) => r.value != null);
      return bars(
        tokens,
        lang,
        rows.map((r) => (code === 'stock_by_warehouse' ? String(r.code) : name(r))),
        [
          {
            name: money ? t('value') : t('items'),
            colour: STOCK,
            data: rows.map((r) => Number(money ? r.value : r.items)),
          },
        ],
        { money, sideways: true },
      );
    }
    return null;
    // `name` depends only on the language
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [code, data, tokens, lang, t]);

  if (data.hidden) return <EmptyState title={t('moneyHidden')} />;

  if (data.value !== undefined) {
    const value = data.value;
    return (
      <>
        <div
          className={`kpi-value${WARNING.includes(code) && Number(value) > 0 ? ' warn' : ''}${
            String(value ?? '').length > 9 ? ' long' : ''
          }`}
        >
          {value == null
            ? '—'
            : MONEY.includes(code)
              ? formatMoney(String(value), lang)
              : localizeDigits(value, lang)}
        </div>
        {value == null && <div className="muted">{t('moneyHidden')}</div>}
        {data.days !== undefined && (
          <div className="muted">{t('days', { days: localizeDigits(data.days, lang) })}</div>
        )}
      </>
    );
  }

  const empty = data.points
    ? data.points.every((p) => !Number(p.receipts) && !Number(p.issues))
    : !data.rows?.length;
  if (empty) return <EmptyState title={t('noData')} />;

  if (option) {
    return (
      <Suspense fallback={<LoadingState />}>
        <EChart option={option} label={title} />
      </Suspense>
    );
  }

  const rows = data.rows ?? [];
  if (code === 'recent_activity') {
    return (
      <ul className="activity">
        {rows.map((r) => (
          <li key={String(r.id)}>
            <Link to={`/stock/transactions/${r.id}`} className="mono">
              {formatDocNo(String(r.number ?? ''))}
            </Link>{' '}
            · {t(`types.${r.type}`)} · {r.warehouse}
            {r.state === 'REVERSED' && <Tag className="activity-tag">{t('reversed')}</Tag>}
            <div className="muted">
              {r.posted_by} · {formatDateTime(String(r.posted_at), lang)}
            </div>
          </li>
        ))}
      </ul>
    );
  }

  const low = code === 'low_stock';
  return (
    <div className="widget-table">
      <table>
        <thead>
          <tr>
            <th>{t('item')}</th>
            {low && <th>{t('warehouse')}</th>}
            <th className="num">{low ? t('available') : t('qty')}</th>
            <th className="num">{low ? t('reorderPoint') : t('lines')}</th>
            {!low && <th className="num">{t('value')}</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={String(r.id)}>
              <td>
                <span className="mono">{r.code}</span> {name(r)}
              </td>
              {low && <td>{r.warehouse}</td>}
              <td className="num">
                <QtyText value={String(low ? r.available : r.qty)} uom={String(r.uom)} /> {r.uom}
              </td>
              <td className="num">
                {low ? (
                  <QtyText value={String(r.reorder_point)} uom={String(r.uom)} />
                ) : (
                  localizeDigits(Number(r.lines), lang)
                )}
              </td>
              {!low && (
                <td className="num">
                  <MoneyText value={r.value as string | null} />
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A card while its layout is being changed: the title is the handle, and it can be taken off the dashboard. */
export function HideButton({ name, onHide }: { name: string; onHide: () => void }) {
  const { t } = useTranslation('analytics');
  return (
    <Button
      size="small"
      aria-label={t('hide', { name })}
      // a press here must not start a drag
      onMouseDown={(e) => e.stopPropagation()}
      onClick={onHide}
    >
      {CROSS}
    </Button>
  );
}
