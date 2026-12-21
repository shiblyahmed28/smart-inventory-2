import { Alert, Button, Form, InputNumber, Modal, Select, Space } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMasterActions } from '@/api/masterdata';
import type { UomConversion } from '@/api/masterdata';
import { usePagedList } from '@/api/paged';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { applyServerErrors, required } from '@/components/formHelpers';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { useListState } from '@/components/useListState';
import { localizeDigits } from '@/i18n/digits';
import { UomSelect } from './selects';

/** Conversion rules between units: "1 BOX = 12 PCS". Rules for one item are made from the item's page. */
export function ConversionsTab() {
  const { t, i18n } = useTranslation('masterdata');
  const can = useCan();
  const canManage = can('masterdata.uom.manage');
  const list = useListState<{ is_active?: string }>({});
  const rows = usePagedList<UomConversion>(
    'uom-conversions',
    '/api/v1/uom-conversions/',
    list.params,
  );
  const actions = useMasterActions('uom-conversions');
  const [dialog, setDialog] = useState<{ row?: UomConversion } | null>(null);

  const columns: TableColumnsType<UomConversion> = [
    {
      title: t('conversions.rule'),
      key: 'rule',
      render: (_, r) => (
        <span>
          1 <span className="mono">{r.from_code}</span> ={' '}
          {localizeDigits(Number(r.factor), i18n.language)}{' '}
          <span className="mono">{r.to_code}</span>
        </span>
      ),
    },
    {
      title: t('conversions.scope'),
      key: 'item',
      render: (_, r) => (r.item ? t('conversions.oneItem') : t('conversions.everyItem')),
    },
    {
      title: t('status'),
      key: 'is_active',
      render: (_, r) => <StatusTag status={activeStatus(r.is_active)} />,
    },
    {
      title: '',
      key: 'actions',
      render: (_, r) =>
        canManage && (
          <Space>
            <Button size="small" onClick={() => setDialog({ row: r })}>
              {t('edit', { ns: 'common' })}
            </Button>
            {r.is_active ? (
              <Button size="small" danger onClick={() => actions.deactivate.mutate(r.id)}>
                {t('deactivate', { ns: 'common' })}
              </Button>
            ) : (
              <Button size="small" onClick={() => actions.reactivate.mutate(r.id)}>
                {t('reactivate', { ns: 'common' })}
              </Button>
            )}
          </Space>
        ),
    },
  ];

  return (
    <div className="card">
      <div className="card-head">
        <h2>{t('conversions.title')}</h2>
        {canManage && (
          <Button type="primary" onClick={() => setDialog({})}>
            {t('conversions.new')}
          </Button>
        )}
      </div>
      <div className="muted" style={{ marginBottom: 12 }}>
        {t('conversions.note')}
      </div>
      <Select
        allowClear
        placeholder={t('status')}
        aria-label={t('status')}
        value={list.filters.is_active}
        onChange={(v) => list.setFilter('is_active', v)}
        style={{ minWidth: 140, marginBottom: 12 }}
        options={[
          { value: 'true', label: t('active', { ns: 'common' }) },
          { value: 'false', label: t('inactive', { ns: 'common' }) },
        ]}
      />
      <DataTable<UomConversion>
        caption={t('conversions.title')}
        rowKey={(r) => r.id}
        columns={columns}
        rows={rows.data?.results}
        total={rows.data?.count ?? 0}
        state={list.table}
        onChange={list.setTable}
        loading={rows.isLoading || rows.isFetching}
        error={rows.error}
        onRetry={() => void rows.refetch()}
        emptyTitle={t('conversions.emptyTitle')}
        emptyText={canManage ? t('conversions.emptyText') : undefined}
      />
      {dialog && <ConversionForm row={dialog.row} onClose={() => setDialog(null)} />}
    </div>
  );
}

/** Make a rule (generic, or for one item when `item` is given) or change the factor of an existing one. */
export function ConversionForm({
  row,
  item,
  onClose,
}: {
  row?: UomConversion;
  /** Make the rule for this item only (the item page). */
  item?: string;
  onClose: () => void;
}) {
  const { t } = useTranslation('masterdata');
  const [form] = Form.useForm();
  const actions = useMasterActions('uom-conversions');
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <Modal
      open
      title={row ? t('conversions.edit') : t('conversions.new')}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={t('save', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={actions.create.isPending || actions.update.isPending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={row ? { ...row, factor: Number(row.factor) } : undefined}
        onFinish={async (values) => {
          setProblem(null);
          try {
            if (row)
              await actions.update.mutateAsync({ id: row.id, factor: String(values.factor) });
            else
              await actions.create.mutateAsync({
                from_uom: values.from_uom,
                to_uom: values.to_uom,
                factor: String(values.factor),
                ...(item ? { item } : {}),
              });
            onClose();
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <Form.Item
          name="from_uom"
          label={t('conversions.from')}
          rules={[required(t)]}
          extra={row ? t('conversions.unitsFixed') : undefined}
        >
          <UomSelect allowClear={false} disabled={Boolean(row)} />
        </Form.Item>
        <Form.Item name="to_uom" label={t('conversions.to')} rules={[required(t)]}>
          <UomSelect allowClear={false} disabled={Boolean(row)} />
        </Form.Item>
        <Form.Item
          name="factor"
          label={t('conversions.factor')}
          extra={t('conversions.factorHint')}
          rules={[
            { required: true, type: 'number', min: 0.000001, message: t('conversions.positive') },
          ]}
        >
          <InputNumber style={{ width: '100%' }} min={0} stringMode={false} />
        </Form.Item>
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}
