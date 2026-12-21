import { Alert, Button, Form, Input, InputNumber, Select, Space, Switch } from 'antd';
import { Modal } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  FIELD_ENTITIES,
  FIELD_TYPES,
  REF_ENTITIES,
  localLabel,
  useMasterActions,
} from '@/api/masterdata';
import type { CustomField, FieldType } from '@/api/masterdata';
import { usePagedList } from '@/api/paged';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { FilterBar } from '@/components/FilterBar';
import { applyServerErrors, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { useListState } from '@/components/useListState';
import { ItemTypeSelect } from './selects';

/** Entities whose custom fields have a screen in this phase; the others are defined here but appear on their forms later. */
const CHOICE_TYPES: FieldType[] = ['CHOICE', 'MULTI'];

/** Custom field definitions: extra fields an organization adds to items, suppliers and later other records. The code,
 * the entity, the type and the reference target are fixed once created, because stored values depend on them. */
export default function CustomFieldsPage() {
  const { t, i18n } = useTranslation('masterdata');
  const can = useCan();
  const canManage = can('masterdata.customfield.manage');
  const list = useListState<{ entity?: string; is_active?: string }>({});
  const rows = usePagedList<CustomField>('custom-fields', '/api/v1/custom-fields/', list.params);
  const actions = useMasterActions('custom-fields');
  const [dialog, setDialog] = useState<{ row?: CustomField } | null>(null);

  const columns: TableColumnsType<CustomField> = [
    {
      title: t('code'),
      dataIndex: 'code',
      key: 'code',
      render: (code: string) => <span className="mono">{code}</span>,
    },
    {
      title: t('customFields.label'),
      key: 'label',
      render: (_, f) => localLabel(f, i18n.language),
    },
    {
      title: t('customFields.entity'),
      key: 'entity',
      render: (_, f) => t(`customFields.entities.${f.entity}`),
    },
    {
      title: t('customFields.type'),
      key: 'data_type',
      render: (_, f) => t(`customFields.types.${f.data_type}`),
    },
    {
      title: t('customFields.required'),
      key: 'is_required',
      render: (_, f) => (f.is_required ? t('yes', { ns: 'common' }) : '—'),
    },
    {
      title: t('customFields.searchable'),
      key: 'is_searchable',
      render: (_, f) => (f.is_searchable ? t('yes', { ns: 'common' }) : '—'),
    },
    {
      title: t('status'),
      key: 'is_active',
      render: (_, f) => <StatusTag status={activeStatus(f.is_active)} />,
    },
    {
      title: '',
      key: 'actions',
      render: (_, f) =>
        canManage && (
          <Space>
            <Button size="small" onClick={() => setDialog({ row: f })}>
              {t('edit', { ns: 'common' })}
            </Button>
            {f.is_active ? (
              <Button size="small" danger onClick={() => actions.deactivate.mutate(f.id)}>
                {t('deactivate', { ns: 'common' })}
              </Button>
            ) : (
              <Button size="small" onClick={() => actions.reactivate.mutate(f.id)}>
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
        title={t('customFields.title')}
        note={t('customFields.note')}
        actions={
          canManage && (
            <Button type="primary" onClick={() => setDialog({})}>
              {t('customFields.new')}
            </Button>
          )
        }
      />
      <div className="card">
        <FilterBar
          search={list.search}
          onSearch={list.setSearch}
          onReset={list.reset}
          searchLabel={t('customFields.search')}
        >
          <Select
            allowClear
            placeholder={t('customFields.entity')}
            aria-label={t('customFields.entity')}
            value={list.filters.entity}
            onChange={(v) => list.setFilter('entity', v)}
            style={{ minWidth: 160 }}
            options={FIELD_ENTITIES.map((e) => ({
              value: e,
              label: t(`customFields.entities.${e}`),
            }))}
          />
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
        <DataTable<CustomField>
          caption={t('customFields.title')}
          rowKey={(f) => f.id}
          columns={columns}
          rows={rows.data?.results}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isLoading || rows.isFetching}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t('customFields.emptyTitle')}
          emptyText={canManage ? t('customFields.emptyText') : undefined}
        />
      </div>
      {dialog && <FieldForm row={dialog.row} onClose={() => setDialog(null)} />}
    </>
  );
}
export { CustomFieldsPage as Component };

function FieldForm({ row, onClose }: { row?: CustomField; onClose: () => void }) {
  const { t } = useTranslation('masterdata');
  const [form] = Form.useForm();
  const actions = useMasterActions('custom-fields');
  const [problem, setProblem] = useState<string | null>(null);
  const dataType: FieldType = Form.useWatch('data_type', form) ?? row?.data_type ?? 'TEXT';
  const entity: string = Form.useWatch('entity', form) ?? row?.entity ?? 'ITEM';
  return (
    <Modal
      open
      width={620}
      title={row ? t('customFields.edit') : t('customFields.new')}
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
        initialValues={
          row ?? {
            entity: 'ITEM',
            data_type: 'TEXT',
            is_required: false,
            is_unique: false,
            is_searchable: false,
            sort_order: 100,
            choices: [],
          }
        }
        onFinish={async (values) => {
          setProblem(null);
          const common = {
            label_en: values.label_en,
            label_bn: values.label_bn ?? '',
            choices: CHOICE_TYPES.includes(dataType)
              ? (values.choices ?? []).map((c: Record<string, string>) => ({
                  value: c.value,
                  label_en: c.label_en,
                  label_bn: c.label_bn ?? '',
                }))
              : [],
            is_required: values.is_required ?? false,
            is_unique: values.is_unique ?? false,
            is_searchable: values.is_searchable ?? false,
            sort_order: values.sort_order ?? 100,
          };
          try {
            if (row) await actions.update.mutateAsync({ id: row.id, ...common });
            else
              await actions.create.mutateAsync({
                ...common,
                entity: values.entity,
                code: values.code,
                data_type: values.data_type,
                item_type: values.entity === 'ITEM' ? (values.item_type ?? null) : null,
                ref_entity: dataType === 'REF' ? values.ref_entity : '',
              });
            onClose();
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <div className="form-grid">
          <Form.Item
            name="entity"
            label={t('customFields.entity')}
            extra={row ? t('customFields.fixed') : undefined}
          >
            <Select
              disabled={Boolean(row)}
              options={FIELD_ENTITIES.map((e) => ({
                value: e,
                label: t(`customFields.entities.${e}`),
              }))}
            />
          </Form.Item>
          <Form.Item
            name="code"
            label={t('code')}
            rules={[required(t)]}
            extra={row ? t('codeFixed') : t('customFields.codeHint')}
          >
            <Input maxLength={40} disabled={Boolean(row)} className="mono" />
          </Form.Item>
          <Form.Item name="label_en" label={t('customFields.labelEn')} rules={[required(t)]}>
            <Input maxLength={200} />
          </Form.Item>
          <Form.Item name="label_bn" label={t('customFields.labelBn')}>
            <Input maxLength={200} lang="bn" />
          </Form.Item>
          <Form.Item
            name="data_type"
            label={t('customFields.type')}
            extra={row ? t('customFields.fixed') : undefined}
          >
            <Select
              disabled={Boolean(row)}
              options={FIELD_TYPES.map((v) => ({ value: v, label: t(`customFields.types.${v}`) }))}
            />
          </Form.Item>
          {dataType === 'REF' && (
            <Form.Item name="ref_entity" label={t('customFields.refEntity')} rules={[required(t)]}>
              <Select
                disabled={Boolean(row)}
                options={REF_ENTITIES.map((v) => ({
                  value: v,
                  label: t(`customFields.refs.${v}`),
                }))}
              />
            </Form.Item>
          )}
          {entity === 'ITEM' && !row && (
            <Form.Item
              name="item_type"
              label={t('customFields.itemType')}
              extra={t('customFields.itemTypeHint')}
            >
              <ItemTypeSelect />
            </Form.Item>
          )}
        </div>
        {CHOICE_TYPES.includes(dataType) && (
          <Form.Item label={t('customFields.choices')} required>
            <Form.List name="choices">
              {(fields, { add, remove }) => (
                <>
                  {fields.map((f) => (
                    <Space key={f.key} align="start" wrap style={{ display: 'flex' }}>
                      <Form.Item name={[f.name, 'value']} rules={[required(t)]}>
                        <Input
                          placeholder={t('customFields.choiceValue')}
                          aria-label={t('customFields.choiceValue')}
                          className="mono"
                        />
                      </Form.Item>
                      <Form.Item name={[f.name, 'label_en']} rules={[required(t)]}>
                        <Input
                          placeholder={t('customFields.labelEn')}
                          aria-label={t('customFields.labelEn')}
                        />
                      </Form.Item>
                      <Form.Item name={[f.name, 'label_bn']}>
                        <Input
                          placeholder={t('customFields.labelBn')}
                          aria-label={t('customFields.labelBn')}
                          lang="bn"
                        />
                      </Form.Item>
                      <Button onClick={() => remove(f.name)}>
                        {t('customFields.removeChoice')}
                      </Button>
                    </Space>
                  ))}
                  <Button onClick={() => add({ value: '', label_en: '', label_bn: '' })}>
                    {t('customFields.addChoice')}
                  </Button>
                </>
              )}
            </Form.List>
          </Form.Item>
        )}
        <div className="form-grid">
          <Form.Item name="is_required" label={t('customFields.required')} valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item name="is_unique" label={t('customFields.unique')} valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item
            name="is_searchable"
            label={t('customFields.searchable')}
            valuePropName="checked"
            extra={t('customFields.searchableHint')}
          >
            <Switch />
          </Form.Item>
          <Form.Item name="sort_order" label={t('customFields.order')}>
            <InputNumber min={0} precision={0} style={{ width: '100%' }} />
          </Form.Item>
        </div>
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}
