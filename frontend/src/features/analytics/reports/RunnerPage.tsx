import { App, Button, Checkbox, Form, Input, Modal, Segmented, Select, Table } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams, useSearchParams } from 'react-router';
import { ApiError } from '@/api/errors';
import {
  useExport,
  useReportPage,
  useReports,
  useSavedReportActions,
  useSavedReports,
} from '@/api/reports';
import type {
  ReportChoice,
  ReportColumn,
  ReportFormat,
  ReportInfo,
  ReportMode,
} from '@/api/reports';
import { CategorySelect } from '@/components/CategorySelect';
import { formatDateTime } from '@/components/datetime';
import { ItemPicker } from '@/components/ItemPicker';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { formatMoney, formatQty } from '@/i18n/decimal';
import { localizeDigits } from '@/i18n/digits';
import { useCan } from '@/auth/useCan';
import { AccessDialog } from './AccessDialog';
import { nameOf } from './names';

type Row = Record<string, string | null> & { key: string };
const PAGE_SIZE = 50;
const FORMATS: ReportFormat[] = ['csv', 'xlsx', 'pdf'];

function shown(row: Row, column: ReportColumn, language: string): string {
  const own = language === 'bn' ? row[`${column.key}_bn`] : undefined;
  const value = own || row[`${column.key}_en`] || row[column.key];
  if (value === null || value === undefined || value === '') return '—';
  if (column.type === 'quantity')
    return formatQty(value, language, typeof row.unit === 'string' ? row.unit : undefined);
  if (column.type === 'money') return formatMoney(value, language);
  if (column.type === 'datetime') return formatDateTime(value, language);
  if (column.type === 'date') return localizeDigits(value.split('-').reverse().join('/'), language);
  if (column.type === 'number') return localizeDigits(value, language);
  return value;
}

export function Component() {
  const { t } = useTranslation('analytics');
  const { code = '' } = useParams();
  const [search] = useSearchParams();
  const savedId = search.get('saved');
  const reports = useReports();
  const saved = useSavedReports();

  if (reports.isPending || (savedId && saved.isPending)) {
    return (
      <>
        <PageHead title={t('report.title')} />
        <LoadingState />
      </>
    );
  }
  if (reports.isError) {
    return (
      <>
        <PageHead title={t('report.title')} />
        <ErrorState title={t('report.loadError')} onRetry={() => void reports.refetch()} />
      </>
    );
  }
  const report = reports.data.results.find((r) => r.code === code);
  if (!report) {
    return (
      <>
        <PageHead title={t('report.title')} />
        <div className="card">
          <EmptyState title={t('report.unknown')} />
        </div>
      </>
    );
  }
  const found = saved.data?.results.find((r) => r.id === savedId && r.report === code);
  return <Runner key={`${code}:${found?.id ?? ''}`} report={report} initial={found?.params} />;
}

function Runner({ report, initial }: { report: ReportInfo; initial?: ReportChoice }) {
  const { t, i18n } = useTranslation('analytics');
  const lang = i18n.language;
  const { message } = App.useApp();
  const defaults = report.columns.filter((c) => c.default).map((c) => c.key);
  const start: ReportChoice = {
    columns: initial?.columns ?? defaults,
    mode: initial?.mode ?? 'separate',
    filters: initial?.filters ?? {},
  };
  const can = useCan();
  const [sharing, setSharing] = useState(false);
  const [draft, setDraft] = useState<ReportChoice>(start);
  const [applied, setApplied] = useState<ReportChoice>(start);
  const [page, setPage] = useState(1);
  const [naming, setNaming] = useState(false);
  const missing = (choice: ReportChoice) =>
    report.filters.filter((f) => f.required && !choice.filters[f.key as 'item']);
  const waiting = missing(applied);
  const result = useReportPage(report.code, applied, page, PAGE_SIZE, !waiting.length);
  const exporting = useExport(report.code);
  const { save } = useSavedReportActions();

  const combined = draft.mode === 'combined';
  const offered = report.columns.filter((c) => !(combined && c.per_warehouse));
  const columns = draft.columns ?? [];
  // nothing to run without a column, and nothing without what the report is about
  const nothing = !offered.some((c) => columns.includes(c.key)) || missing(draft).length > 0;
  const has = (key: string) => report.filters.find((f) => f.key === key);
  const change = (next: Partial<ReportChoice>) => setDraft((d) => ({ ...d, ...next }));
  const filter = (next: Partial<ReportChoice['filters']>) =>
    setDraft((d) => ({ ...d, filters: { ...d.filters, ...next } }));
  const run = () => {
    setApplied(draft);
    setPage(1);
  };
  const say = (error: unknown) =>
    void message.error(error instanceof ApiError ? error.message : t('report.loadError'));

  const exportAs = (format: ReportFormat) => {
    run(); // what is on the screen is what is in the file
    exporting.mutate(
      { ...draft, format, language: lang },
      {
        onSuccess: (queued) => {
          if (queued) void message.info(t('report.queuedHistory'));
        },
        onError: say,
      },
    );
  };

  const byKey = new Map(report.columns.map((c) => [c.key, c]));
  const data = result.data;
  const visible = (data?.columns ?? [])
    .map((key) => byKey.get(key))
    .filter((c): c is ReportColumn => Boolean(c));
  const numeric = (c: ReportColumn) => ['quantity', 'money', 'number'].includes(c.type);
  const tableColumns: TableColumnsType<Row> = visible.map((c) => ({
    key: c.key,
    title: nameOf(c, lang),
    align: numeric(c) ? 'right' : 'left',
    render: (_, row) => shown(row, c, lang),
  }));
  const rows: Row[] = (data?.results ?? []).map((r, n) => ({ ...r, key: `${page}-${n}` }) as Row);
  const totals = data && Object.keys(data.totals).length ? data.totals : null;
  const counted = report.warehouses.filter(
    (w) => !applied.filters.warehouses?.length || applied.filters.warehouses.includes(w.id),
  );

  return (
    <>
      <PageHead
        title={nameOf(report, lang)}
        actions={
          <>
            {can('analytics.report.manage') && (
              <Button onClick={() => setSharing(true)}>{t('access.open')}</Button>
            )}
            <Button onClick={() => setNaming(true)} disabled={nothing}>
              {t('report.saveAs')}
            </Button>
            {FORMATS.filter((f) => report.formats.includes(f)).map((format) => (
              <Button
                key={format}
                type={format === 'pdf' ? 'primary' : 'default'}
                disabled={nothing || exporting.isPending}
                loading={exporting.isPending && exporting.variables?.format === format}
                onClick={() => exportAs(format)}
              >
                {t(`report.format.${format}`)}
              </Button>
            ))}
          </>
        }
      />
      <div className="card">
        <div className="filter-bar report-filters" role="search">
          {report.supports_combined && (
            <Segmented
              value={draft.mode}
              onChange={(v) => change({ mode: v as ReportMode })}
              options={[
                { value: 'separate', label: t('report.separate') },
                { value: 'combined', label: t('report.combined') },
              ]}
            />
          )}
          {report.warehouse_based && (
            <Select
              className="dash-filter"
              mode="multiple"
              allowClear
              maxTagCount="responsive"
              aria-label={t('warehouses')}
              placeholder={t('allWarehouses')}
              value={draft.filters.warehouses ?? []}
              onChange={(v: string[]) => filter({ warehouses: v.length ? v : undefined })}
              optionFilterProp="label"
              options={report.warehouses.map((w) => ({
                value: w.id,
                label: `${w.code} · ${nameOf(w, lang)}`,
              }))}
            />
          )}
          {has('item') && (
            <div className="dash-filter">
              <ItemPicker
                value={draft.filters.item}
                onChange={(v) => filter({ item: v ?? undefined })}
              />
            </div>
          )}
          {(['date_from', 'date_to'] as const).map((key) => {
            const spec = has(key);
            return (
              spec && (
                <label key={key} className="date-filter">
                  <span className="muted">{nameOf(spec, lang)}</span>
                  <Input
                    type="date"
                    value={draft.filters[key] ?? ''}
                    onChange={(e) => filter({ [key]: e.target.value || undefined })}
                  />
                </label>
              )
            );
          })}
          {has('days') && (
            <Input
              className="dash-filter"
              type="number"
              min={1}
              max={3660}
              inputMode="numeric"
              aria-label={t('report.days')}
              placeholder={t('report.days')}
              value={draft.filters.days ?? ''}
              onChange={(e) => {
                const days = Math.min(3660, Math.floor(Number(e.target.value)));
                filter({ days: days >= 1 ? days : undefined });
              }}
              onPressEnter={run}
            />
          )}
          {has('category') && (
            <CategorySelect
              className="dash-filter"
              value={draft.filters.category}
              onChange={(v) => filter({ category: v })}
              label={t('category')}
              placeholder={t('allCategories')}
            />
          )}
          {report.filters.map((spec) => {
            const key = spec.key as 'search' | 'receiver_type' | 'department' | 'purpose';
            const label = nameOf(spec, lang);
            if (spec.type === 'choice') {
              return (
                <Select
                  key={key}
                  className="dash-filter"
                  allowClear
                  aria-label={label}
                  placeholder={label}
                  value={draft.filters[key]}
                  onChange={(v: string | undefined) => filter({ [key]: v })}
                  options={(spec.choices ?? []).map((c) => ({
                    value: c.value,
                    label: nameOf(c, lang),
                  }))}
                />
              );
            }
            return (
              spec.type === 'text' && (
                <Input
                  key={key}
                  className="dash-filter"
                  allowClear
                  aria-label={label}
                  placeholder={label}
                  value={draft.filters[key] ?? ''}
                  onChange={(e) => filter({ [key]: e.target.value || undefined })}
                  onPressEnter={run}
                />
              )
            );
          })}
          <Button type="primary" onClick={run} disabled={nothing}>
            {t('report.run')}
          </Button>
        </div>
        <fieldset className="report-columns">
          <legend>{t('report.columnsNote')}</legend>
          <Checkbox.Group
            value={columns}
            onChange={(v) => change({ columns: v as string[] })}
            options={offered.map((c) => ({ value: c.key, label: nameOf(c, lang) }))}
          />
          {nothing && <div className="muted">{t('report.chooseColumn')}</div>}
        </fieldset>
        {waiting.length ? (
          <EmptyState title={t('report.pick', { name: nameOf(waiting[0]!, lang) })} />
        ) : result.isError ? (
          <ErrorState title={t('report.loadError')} onRetry={() => void result.refetch()} />
        ) : (
          <Table<Row>
            aria-label={nameOf(report, lang)}
            size="small"
            columns={tableColumns}
            dataSource={rows}
            loading={result.isFetching}
            scroll={{ x: 'max-content' }}
            locale={{
              emptyText: result.isPending ? (
                ' '
              ) : (
                <EmptyState title={t('report.empty')} text={t('report.emptyText')} />
              ),
            }}
            pagination={{
              current: page,
              pageSize: PAGE_SIZE,
              total: data?.count ?? 0,
              showSizeChanger: false,
              hideOnSinglePage: true,
              onChange: setPage,
              itemRender: (n, type, element) =>
                type === 'page' ? <a>{localizeDigits(n, lang)}</a> : element,
            }}
            summary={() =>
              totals && rows.length ? (
                <Table.Summary.Row>
                  {visible.map((c, n) => (
                    <Table.Summary.Cell key={c.key} index={n} align={numeric(c) ? 'right' : 'left'}>
                      <b>
                        {totals[c.key] !== undefined
                          ? formatMoney(totals[c.key] ?? '0', lang)
                          : n === 0
                            ? t('report.total')
                            : ''}
                      </b>
                    </Table.Summary.Cell>
                  ))}
                </Table.Summary.Row>
              ) : null
            }
          />
        )}
        <div className="report-foot muted">
          {data && <span>{t('report.rowCount', { count: localizeDigits(data.count, lang) })}</span>}
          {report.warehouse_based && (
            <span>
              {counted.length > 12
                ? t('noteMany', { count: localizeDigits(counted.length, lang) })
                : counted.length
                  ? t('report.counted', { names: counted.map((w) => w.code).join(', ') })
                  : t('noteNone')}
            </span>
          )}
        </div>
      </div>
      {naming && (
        <NameDialog
          saving={save.isPending}
          onCancel={() => setNaming(false)}
          onSave={(name) =>
            save.mutate(
              { ...draft, report: report.code, name },
              {
                onSuccess: () => {
                  setNaming(false);
                  void message.success(t('report.saved'));
                },
                onError: say,
              },
            )
          }
        />
      )}
      {sharing && (
        <AccessDialog
          code={report.code}
          actions={['view', ...report.formats.map((f) => `export_${f}` as const)]}
          onClose={() => setSharing(false)}
        />
      )}
    </>
  );
}

function NameDialog({
  saving,
  onSave,
  onCancel,
}: {
  saving: boolean;
  onSave: (name: string) => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation('analytics');
  const [form] = Form.useForm<{ name: string }>();
  return (
    <Modal
      open
      title={t('report.saveTitle')}
      okText={t('report.save')}
      cancelText={t('cancel')}
      confirmLoading={saving}
      onCancel={onCancel}
      onOk={() => form.submit()}
    >
      <Form form={form} layout="vertical" onFinish={(v) => onSave(v.name.trim())}>
        <Form.Item
          name="name"
          label={t('report.name')}
          rules={[{ required: true, whitespace: true, message: t('report.nameRequired') }]}
        >
          <Input maxLength={120} autoFocus />
        </Form.Item>
      </Form>
    </Modal>
  );
}
