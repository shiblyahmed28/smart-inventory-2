import { errorText } from '@/api/errors';
import { App, Button, Segmented, Select, Space, Tag } from 'antd';
import { lazy, Suspense, useState } from 'react';
import type { CSSProperties } from 'react';
import { useTranslation } from 'react-i18next';
import { useDashboards, useLayoutActions } from '@/api/analytics';
import type { Dashboard, Placed, SavedFilters } from '@/api/analytics';
import { ApiError } from '@/api/errors';
import { useCan } from '@/auth/useCan';
import { CategorySelect } from '@/components/CategorySelect';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { localizeDigits } from '@/i18n/digits';
import { compact, toSave } from './layout';
import { HideButton, WidgetCard } from './WidgetCard';
import type { CardFilters } from './WidgetCard';
import { RoleLayoutDialog } from './RoleLayoutDialog';

const EditGrid = lazy(() => import('./EditGrid'));

const PERIODS = [7, 30, 90, 365];
const DEFAULT_DAYS = 30;

/** `days` back from today, today included, as the API writes dates. */
export function daysAgo(days: number, today = new Date()): string {
  const day = new Date(today);
  day.setDate(day.getDate() - (days - 1));
  const two = (n: number) => String(n).padStart(2, '0');
  return `${day.getFullYear()}-${two(day.getMonth() + 1)}-${two(day.getDate())}`;
}

export function Component() {
  const { t } = useTranslation('analytics');
  const found = useDashboards();
  const [chosen, setChosen] = useState<string>();

  if (found.isPending) {
    return (
      <>
        <PageHead title={t('title')} />
        <LoadingState />
      </>
    );
  }
  if (found.isError) {
    const refused = found.error instanceof ApiError && found.error.status === 403;
    return (
      <>
        <PageHead title={t('title')} />
        <div className="card">
          {refused ? (
            <EmptyState title={t('noAccess')} />
          ) : (
            <ErrorState title={t('loadError')} onRetry={() => void found.refetch()} />
          )}
        </div>
      </>
    );
  }
  const boards = found.data.results;
  const board = boards.find((b) => b.code === chosen) ?? boards[0];
  if (!board) return <EmptyState title={t('noAccess')} />;
  return <Board key={board.code} board={board} boards={boards} onChoose={setChosen} />;
}

function Board({
  board,
  boards,
  onChoose,
}: {
  board: Dashboard;
  boards: Dashboard[];
  onChoose: (code: string) => void;
}) {
  const { t, i18n } = useTranslation('analytics');
  const { message } = App.useApp();
  const can = useCan();
  const actions = useLayoutActions(board.code);
  const [days, setDays] = useState(board.filters.days ?? DEFAULT_DAYS);
  const [warehouses, setWarehouses] = useState<string[]>(board.filters.warehouses ?? []);
  const [category, setCategory] = useState(board.filters.category ?? undefined);
  const [draft, setDraft] = useState<Placed[] | null>(null);
  const [forRole, setForRole] = useState(false);
  const lang = i18n.language;
  const title = (x: { title_en: string; title_bn: string }) =>
    lang === 'bn' ? x.title_bn : x.title_en;

  const filters: CardFilters = {
    date_from: days === DEFAULT_DAYS ? undefined : daysAgo(days),
    warehouse: warehouses.length ? warehouses : undefined,
    category,
  };
  const widgets = new Map(board.widgets.map((w) => [w.code, w]));
  const layout = draft ?? board.layout;
  const shown = compact(layout.filter((x) => widgets.has(x.code)));
  const hidden = layout.filter((x) => x.hidden && widgets.has(x.code));
  const inScope = board.warehouses;
  const note = !inScope.length
    ? t('noteNone')
    : inScope.length <= 6
      ? t('note', {
          names: inScope
            .map((w) => `${w.code} ${(lang === 'bn' && w.name_bn) || w.name_en}`)
            .join(', '),
        })
      : t('noteMany', { count: localizeDigits(inScope.length, lang) });

  const saved: SavedFilters = { days, warehouses, category: category ?? null };
  const save = () =>
    actions.save.mutate(
      { layout: toSave(shown, hidden), filters: saved },
      {
        onSuccess: () => {
          setDraft(null);
          void message.success(t('saved'));
        },
        onError: (error) => void message.error(error.message),
      },
    );
  const reset = () =>
    actions.reset.mutate(undefined, {
      onSuccess: () => {
        setDraft(null);
        void message.success(t('resetDone'));
      },
      onError: (error) => void message.error(error.message),
    });
  const mark = (code: string, gone: boolean) =>
    setDraft((now) =>
      (now ?? board.layout).map((x) => (x.code === code ? { ...x, hidden: gone } : x)),
    );

  return (
    <>
      <PageHead title={t('title')} note={note} />
      <Space wrap className="dash-bar">
        {boards.length > 1 && (
          <Segmented
            aria-label={t('which')}
            value={board.code}
            onChange={(v) => onChoose(String(v))}
            options={boards.map((b) => ({ value: b.code, label: title(b) }))}
          />
        )}
        <Select
          className="dash-filter"
          aria-label={t('period')}
          value={days}
          onChange={setDays}
          options={PERIODS.map((n) => ({ value: n, label: t(`days${n}`) }))}
        />
        <Select
          className="dash-filter"
          mode="multiple"
          maxTagCount="responsive"
          allowClear
          aria-label={t('warehouses')}
          placeholder={t('allWarehouses')}
          value={warehouses}
          onChange={setWarehouses}
          optionFilterProp="label"
          popupMatchSelectWidth={false}
          options={inScope.map((w) => ({
            value: w.id,
            label: `${w.code} · ${(lang === 'bn' && w.name_bn) || w.name_en}`,
          }))}
        />
        {can('masterdata.item.view') && (
          <CategorySelect
            className="dash-filter"
            value={category}
            onChange={setCategory}
            label={t('category')}
            placeholder={t('allCategories')}
          />
        )}
        {draft === null ? (
          <Button onClick={() => setDraft(board.layout)}>{t('edit')}</Button>
        ) : (
          <>
            <Button type="primary" loading={actions.save.isPending} onClick={save}>
              {t('save')}
            </Button>
            <Button onClick={() => setDraft(null)}>{t('cancel')}</Button>
            {can('analytics.dashboard.manage') && (
              <Button onClick={() => setForRole(true)}>{t('saveForRole')}</Button>
            )}
            <Button loading={actions.reset.isPending} onClick={reset}>
              {t('reset')}
            </Button>
          </>
        )}
      </Space>

      {forRole && (
        <RoleLayoutDialog
          busy={actions.saveForRole.isPending}
          onClose={() => setForRole(false)}
          onSave={(role) =>
            actions.saveForRole.mutate(
              { role, layout: toSave(shown, hidden), filters: saved },
              {
                onSuccess: () => {
                  setForRole(false);
                  void message.success(t('savedForRole'));
                },
                onError: (error) => void message.error(errorText(error)),
              },
            )
          }
        />
      )}
      {draft !== null && (
        <div className="dash-hint muted">
          {t('editHint')}
          {hidden.length > 0 && (
            <div>
              {t('hidden')}:{' '}
              {hidden.map((x) => {
                const name = title(widgets.get(x.code)!);
                return (
                  <Tag key={x.code}>
                    <Button type="link" size="small" onClick={() => mark(x.code, false)}>
                      {t('show', { name })}
                    </Button>
                  </Tag>
                );
              })}
            </div>
          )}
        </div>
      )}

      {draft !== null ? (
        <Suspense fallback={<LoadingState />}>
          <EditGrid layout={shown} onChange={(next) => setDraft([...next, ...hidden])}>
            {(item) => {
              const widget = widgets.get(item.code)!;
              return (
                <WidgetCard
                  widget={widget}
                  filters={filters}
                  extra={<HideButton name={title(widget)} onHide={() => mark(item.code, true)} />}
                />
              );
            }}
          </EditGrid>
        </Suspense>
      ) : (
        <div className="dash-grid">
          {shown.map((item) => (
            <div
              key={item.code}
              className="dash-cell"
              style={
                {
                  '--col': item.x + 1,
                  '--span': item.w,
                  '--row': item.y + 1,
                  '--rows': item.h,
                } as CSSProperties
              }
            >
              <WidgetCard widget={widgets.get(item.code)!} filters={filters} />
            </div>
          ))}
        </div>
      )}
    </>
  );
}
