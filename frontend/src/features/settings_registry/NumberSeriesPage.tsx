import { Alert, Button, Form, Input, Modal, Select } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { usePagedList } from '@/api/paged';
import { useNumberSeriesActions } from '@/api/settings';
import type { NumberSeries } from '@/api/settings';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { applyServerErrors, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { useListState } from '@/components/useListState';
import { localizeDigits } from '@/i18n/digits';

// FUTURE(13.3): preview of the next number, per-year history, import of a client's old series.
export default function NumberSeriesPage() {
  const { t, i18n } = useTranslation('settings');
  const list = useListState({});
  const series = usePagedList<NumberSeries>('number-series', '/api/v1/number-series/', list.params);
  const can = useCan();
  const editable = can('settings.config.manage');
  const [dialog, setDialog] = useState<{ row: NumberSeries | null } | null>(null);

  const columns: TableColumnsType<NumberSeries> = [
    { title: t('numbering.docType'), dataIndex: 'doc_type', key: 'doc_type', sorter: true },
    {
      title: t('numbering.period'),
      key: 'period',
      render: (_, row) =>
        row.period === 'ALL' ? t('numbering.ever') : localizeDigits(row.period, i18n.language),
    },
    { title: t('numbering.warehouse'), key: 'warehouse', render: (_, row) => row.warehouse ?? '—' },
    { title: t('numbering.prefix'), dataIndex: 'prefix', key: 'prefix' },
    {
      title: t('numbering.pattern'),
      key: 'pattern',
      render: (_, row) => <span className="mono">{row.pattern}</span>,
    },
    {
      title: t('numbering.reset'),
      key: 'reset',
      render: (_, row) => t(`numbering.resets.${row.reset}`),
    },
    {
      title: t('numbering.digits'),
      key: 'digits',
      render: (_, row) => t(`numbering.digitKinds.${row.digits}`),
    },
    {
      title: t('numbering.next'),
      key: 'next_value',
      align: 'right',
      render: (_, row) => localizeDigits(row.next_value, i18n.language),
    },
    ...(editable
      ? [
          {
            title: '',
            key: 'actions',
            render: (_: unknown, row: NumberSeries) => (
              <Button size="small" onClick={() => setDialog({ row })}>
                {t('edit', { ns: 'common' })}
              </Button>
            ),
          },
        ]
      : []),
  ];

  return (
    <>
      <PageHead
        title={t('numbering.title')}
        note={t('numbering.note')}
        actions={
          editable && (
            <Button type="primary" onClick={() => setDialog({ row: null })}>
              {t('numbering.add')}
            </Button>
          )
        }
      />
      <div className="card">
        <DataTable<NumberSeries>
          caption={t('numbering.title')}
          rowKey={(row) => row.id}
          columns={columns}
          rows={series.data?.results}
          total={series.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={series.isLoading || series.isFetching}
          error={series.error}
          onRetry={() => void series.refetch()}
          emptyTitle={t('numbering.emptyTitle')}
          emptyText={t('numbering.emptyText')}
        />
      </div>
      {dialog && <SeriesModal row={dialog.row} onClose={() => setDialog(null)} />}
    </>
  );
}
export { NumberSeriesPage as Component };

function SeriesModal({ row, onClose }: { row: NumberSeries | null; onClose: () => void }) {
  const { t } = useTranslation('settings');
  const actions = useNumberSeriesActions();
  const [form] =
    Form.useForm<Pick<NumberSeries, 'doc_type' | 'prefix' | 'pattern' | 'reset' | 'digits'>>();
  const [problem, setProblem] = useState<string | null>(null);

  const submit = async () => {
    const values = await form.validateFields().catch(() => null);
    if (!values) return;
    setProblem(null);
    try {
      if (row)
        await actions.update.mutateAsync({
          id: row.id,
          prefix: values.prefix,
          pattern: values.pattern,
          reset: values.reset,
          digits: values.digits,
        });
      else await actions.create.mutateAsync(values);
      onClose();
    } catch (error) {
      setProblem(applyServerErrors(form, error));
    }
  };

  return (
    <Modal
      open
      title={row ? t('numbering.editTitle') : t('numbering.add')}
      okText={t('save', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={actions.create.isPending || actions.update.isPending}
      onOk={() => void submit()}
      onCancel={onClose}
    >
      {problem && <Alert type="error" showIcon title={problem} style={{ marginBottom: 12 }} />}
      <Form
        form={form}
        layout="vertical"
        initialValues={
          row ?? { pattern: '{PREFIX}-{YYYY}-{SEQ:6}', reset: 'FISCAL_YEAR', digits: 'latin' }
        }
      >
        <Form.Item name="doc_type" label={t('numbering.docType')} rules={[required(t)]}>
          <Input disabled={row !== null} maxLength={60} />
        </Form.Item>
        <Form.Item name="prefix" label={t('numbering.prefix')} rules={[required(t)]}>
          <Input maxLength={20} />
        </Form.Item>
        <Form.Item
          name="pattern"
          label={t('numbering.pattern')}
          extra={t('numbering.patternHint')}
          rules={[required(t)]}
        >
          <Input maxLength={100} className="mono" />
        </Form.Item>
        <Form.Item name="reset" label={t('numbering.reset')}>
          <Select
            options={(['FISCAL_YEAR', 'MONTH', 'NEVER'] as const).map((value) => ({
              value,
              label: t(`numbering.resets.${value}`),
            }))}
          />
        </Form.Item>
        <Form.Item name="digits" label={t('numbering.digits')} extra={t('numbering.digitsHint')}>
          <Select
            options={(['latin', 'bangla'] as const).map((value) => ({
              value,
              label: t(`numbering.digitKinds.${value}`),
            }))}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
