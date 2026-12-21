import { Button, Table, Tabs } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useLabelTemplates, usePrintJobs } from '@/api/labels';
import type { LabelTemplate, PrintJob } from '@/api/labels';
import { localName } from '@/api/masterdata';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { formatDateTime } from '@/components/datetime';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState } from '@/components/states';
import { useListState } from '@/components/useListState';
import { localizeDigits } from '@/i18n/digits';
import { TemplateForm } from './TemplateForm';

export default function LabelsPage() {
  const { t } = useTranslation('identification');
  return (
    <>
      <PageHead title={t('title')} note={t('note')} />
      <div className="card">
        <Tabs
          destroyOnHidden
          items={[
            { key: 'templates', label: t('tabs.templates'), children: <Templates /> },
            { key: 'history', label: t('tabs.history'), children: <History /> },
          ]}
        />
      </div>
    </>
  );
}
export { LabelsPage as Component };

function Templates() {
  const { t, i18n } = useTranslation('identification');
  const can = useCan();
  const rows = useLabelTemplates();
  const [editing, setEditing] = useState<LabelTemplate | 'new' | null>(null);
  const manage = can('identification.template.manage');
  const digits = (v: string | number) => localizeDigits(Number(v), i18n.language);
  if (rows.isError)
    return <ErrorState title={t('templatesError')} onRetry={() => void rows.refetch()} />;
  return (
    <>
      {manage && (
        <div className="tab-actions">
          <Button type="primary" onClick={() => setEditing('new')}>
            {t('newTemplate')}
          </Button>
        </div>
      )}
      <Table<LabelTemplate>
        aria-label={t('tabs.templates')}
        size="small"
        rowKey="id"
        loading={rows.isLoading}
        dataSource={rows.data?.results ?? []}
        pagination={false}
        scroll={{ x: 'max-content' }}
        locale={{ emptyText: <EmptyState title={t('noTemplates')} /> }}
        columns={[
          {
            title: t('code'),
            key: 'code',
            render: (_, x) => <span className="mono">{x.code}</span>,
          },
          { title: t('name'), key: 'name', render: (_, x) => localName(x, i18n.language) },
          { title: t('layout'), key: 'layout', render: (_, x) => t(`layouts.${x.layout}`) },
          {
            title: t('width'),
            key: 'w',
            align: 'right',
            render: (_, x) => digits(x.width_mm),
          },
          {
            title: t('height'),
            key: 'h',
            align: 'right',
            render: (_, x) => digits(x.height_mm),
          },
          {
            title: t('symbology'),
            key: 'symbology',
            render: (_, x) => t(`symbologies.${x.symbology}`),
          },
          {
            title: '',
            key: 'edit',
            render: (_, x) =>
              manage ? (
                <Button size="small" onClick={() => setEditing(x)}>
                  {t('edit', { ns: 'common' })}
                </Button>
              ) : null,
          },
        ]}
      />
      {editing && (
        <TemplateForm
          template={editing === 'new' ? undefined : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </>
  );
}

function History() {
  const { t, i18n } = useTranslation('identification');
  const list = useListState<Record<string, never>>({});
  const rows = usePrintJobs(list.params);
  const lang = i18n.language;
  return (
    <DataTable<PrintJob>
      caption={t('tabs.history')}
      rowKey={(r) => r.id}
      rows={rows.data?.results}
      total={rows.data?.count ?? 0}
      state={list.table}
      onChange={list.setTable}
      loading={rows.isFetching}
      error={rows.error}
      onRetry={() => void rows.refetch()}
      emptyTitle={t('history.empty')}
      columns={[
        {
          title: t('history.when'),
          key: 'when',
          render: (_, r) => formatDateTime(r.created_at, lang),
        },
        { title: t('history.by'), key: 'by', dataIndex: 'printed_by' },
        { title: t('template'), key: 'template', dataIndex: 'template_code' },
        { title: t('format'), key: 'format', dataIndex: 'format' },
        {
          title: t('history.labels'),
          key: 'labels',
          align: 'right',
          render: (_, r) => localizeDigits(r.label_count, lang),
        },
      ]}
    />
  );
}
