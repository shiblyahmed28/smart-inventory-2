import { Alert, Button, Form, Input, Modal, Select, Space } from 'antd';
import type { FormInstance, TableColumnsType } from 'antd';
import { useState } from 'react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { localName, useMasterActions } from '@/api/masterdata';
import type { Master } from '@/api/masterdata';
import { usePagedList } from '@/api/paged';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { FilterBar } from '@/components/FilterBar';
import { applyServerErrors, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { useListState } from '@/components/useListState';

export interface MasterPageConfig<T extends Master> {
  /** `/api/v1/<resource>/` and the query key. */
  resource: string;
  /** Key prefix in the `masterdata` namespace: `<i18n>.title`, `.note`, `.new`, `.edit`, `.emptyTitle`, `.emptyText`. */
  i18n: string;
  /** The permission that changes this master (reading is `masterdata.item.view`). */
  manage: string;
  /** Columns between the name and the status. */
  columns?: TableColumnsType<T>;
  hiddenByDefault?: string[];
  /** The form fields after the code and the names. */
  fields?: (ctx: { form: FormInstance; editing: T | undefined }) => ReactNode;
  /** Form values for an existing row (default: the row itself). */
  initialValues?: (row: T) => Record<string, unknown>;
  /** Form values to start a new row with. */
  newValues?: Record<string, unknown>;
  /** What to send (default: the form values, empty strings kept so a field can be cleared). */
  toBody?: (values: Record<string, unknown>, editing: T | undefined) => Record<string, unknown>;
  /** Extra content under the form of an existing row (attachments, ...). */
  extras?: (row: T) => ReactNode;
}

/** The list-and-dialog screen every simple master shares: search, active filter, column chooser, create, edit,
 * deactivate and reactivate. The code is fixed once created (the API never changes it). */
export function MasterListPage<T extends Master>({ cfg }: { cfg: MasterPageConfig<T> }) {
  const { t, i18n } = useTranslation('masterdata');
  const can = useCan();
  const canManage = can(cfg.manage);
  const list = useListState<{ is_active?: string }>({});
  const rows = usePagedList<T>(cfg.resource, `/api/v1/${cfg.resource}/`, list.params);
  const actions = useMasterActions(cfg.resource);
  const [dialog, setDialog] = useState<{ row?: T } | null>(null);

  const columns: TableColumnsType<T> = [
    {
      title: t('code'),
      dataIndex: 'code',
      key: 'code',
      sorter: true,
      render: (code: string) => <span className="mono">{code}</span>,
    },
    {
      title: t('name'),
      key: 'name_en',
      sorter: true,
      render: (_, r) => localName(r, i18n.language),
    },
    ...(cfg.columns ?? []),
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
    <>
      <PageHead
        title={t(`${cfg.i18n}.title`)}
        note={t(`${cfg.i18n}.note`)}
        actions={
          canManage && (
            <Button type="primary" onClick={() => setDialog({})}>
              {t(`${cfg.i18n}.new`)}
            </Button>
          )
        }
      />
      <div className="card">
        <FilterBar
          search={list.search}
          onSearch={list.setSearch}
          onReset={list.reset}
          searchLabel={t('searchCodeName')}
        >
          <Select
            allowClear
            placeholder={t('status')}
            aria-label={t('status')}
            value={list.filters.is_active}
            onChange={(v) => list.setFilter('is_active', v)}
            style={{ minWidth: 140 }}
            options={[
              { value: 'true', label: t('active', { ns: 'common' }) },
              { value: 'false', label: t('inactive', { ns: 'common' }) },
            ]}
          />
        </FilterBar>
        <DataTable<T>
          caption={t(`${cfg.i18n}.title`)}
          rowKey={(r) => r.id}
          columns={columns}
          rows={rows.data?.results}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isLoading || rows.isFetching}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t(`${cfg.i18n}.emptyTitle`)}
          emptyText={canManage ? t(`${cfg.i18n}.emptyText`) : undefined}
          hiddenByDefault={cfg.hiddenByDefault}
        />
      </div>
      {dialog && <MasterForm cfg={cfg} editing={dialog.row} onClose={() => setDialog(null)} />}
    </>
  );
}

function MasterForm<T extends Master>({
  cfg,
  editing,
  onClose,
}: {
  cfg: MasterPageConfig<T>;
  editing: T | undefined;
  onClose: () => void;
}) {
  const { t } = useTranslation('masterdata');
  const [form] = Form.useForm();
  const actions = useMasterActions(cfg.resource);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <Modal
      open
      title={editing ? t(`${cfg.i18n}.edit`) : t(`${cfg.i18n}.new`)}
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
        initialValues={editing ? (cfg.initialValues?.(editing) ?? editing) : cfg.newValues}
        onFinish={async (values) => {
          setProblem(null);
          const body = cfg.toBody ? cfg.toBody(values, editing) : values;
          try {
            if (editing) {
              // the code is fixed once created, so it is never sent on a change
              const changes = { ...body };
              delete changes.code;
              await actions.update.mutateAsync({ id: editing.id, ...changes });
            } else await actions.create.mutateAsync(body);
            onClose();
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <Form.Item
          name="code"
          label={t('code')}
          rules={[required(t)]}
          extra={editing ? t('codeFixed') : t('codeHint')}
        >
          <Input maxLength={40} disabled={Boolean(editing)} className="mono" />
        </Form.Item>
        <Form.Item name="name_en" label={t('nameEn')} rules={[required(t)]}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="name_bn" label={t('nameBn')}>
          <Input maxLength={200} lang="bn" />
        </Form.Item>
        {cfg.fields?.({ form, editing })}
        {problem && <Alert type="error" showIcon title={problem} />}
        {editing && cfg.extras?.(editing)}
      </Form>
    </Modal>
  );
}
