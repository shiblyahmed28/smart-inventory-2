import { Alert, Button, Form, Input, InputNumber, Modal, Select, Space, Switch, Table } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError } from '@/api/errors';
import {
  ABC_CLASSES,
  useItemPolicies,
  usePolicyActions,
  useRuleActions,
  useTypeRules,
} from '@/api/warehouses';
import type { ItemPolicy, ItemPolicyInput, TypeRule, Warehouse } from '@/api/warehouses';
import { useCan } from '@/auth/useCan';
import { ItemPicker } from '@/components/ItemPicker';
import { LocationTreeSelect } from '@/components/LocationTreeSelect';
import { applyServerErrors } from '@/components/formHelpers';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { localizeDigits } from '@/i18n/digits';
import { ItemTypeSelect } from '@/features/masterdata/selects';

const QTY = ['min_qty', 'max_qty', 'reorder_point', 'reorder_qty'] as const;
type Draft = {
  is_allowed: boolean;
  min_qty: number | null;
  max_qty: number | null;
  reorder_point: number | null;
  reorder_qty: number | null;
  lead_time_days: number | null;
  default_location: string | null;
  abc_class: ItemPolicy['abc_class'];
};
const toDraft = (p: ItemPolicy): Draft => ({
  is_allowed: p.is_allowed,
  min_qty: p.min_qty === null ? null : Number(p.min_qty),
  max_qty: p.max_qty === null ? null : Number(p.max_qty),
  reorder_point: p.reorder_point === null ? null : Number(p.reorder_point),
  reorder_qty: p.reorder_qty === null ? null : Number(p.reorder_qty),
  lead_time_days: p.lead_time_days,
  default_location: p.default_location,
  abc_class: p.abc_class,
});
const toBody = (d: Draft): ItemPolicyInput => ({
  is_allowed: d.is_allowed,
  ...Object.fromEntries(QTY.map((k) => [k, d[k] === null ? null : String(d[k])])),
  lead_time_days: d.lead_time_days,
  default_location: d.default_location,
  abc_class: d.abc_class,
});

/** What this warehouse does with each item: may it be held here, its minimum, maximum and reorder levels, lead time,
 * default location and ABC class; plus whether a whole item type may be held here. The item's own row wins over its
 * type's rule; with neither, the item is allowed. Editing needs `warehouses.policy.manage` in this warehouse. */
export function PoliciesTab({ warehouse }: { warehouse: Warehouse }) {
  const { t, i18n } = useTranslation('warehouses');
  const can = useCan();
  const canManage = can('warehouses.policy.manage', warehouse.id);
  const [search, setSearch] = useState('');
  const [pageNo, setPageNo] = useState(1);
  const policies = useItemPolicies(warehouse.id, { search, page: pageNo, page_size: 20 });
  const actions = usePolicyActions();
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const digits = (v: string | number | null) =>
    v === null ? '—' : localizeDigits(Number(v), i18n.language);

  const run = async (work: () => Promise<unknown>) => {
    setMessage(null);
    try {
      await work();
      return true;
    } catch (error) {
      setMessage(error instanceof ApiError ? error.localized() : t('locations.failed'));
      return false;
    }
  };
  const patch = (k: keyof Draft, v: Draft[keyof Draft]) =>
    setDraft((d) => (d ? { ...d, [k]: v } : d));

  const num = (key: (typeof QTY)[number] | 'lead_time_days', label: string) => ({
    title: label,
    key,
    align: 'right' as const,
    render: (_: unknown, p: ItemPolicy) =>
      editing === p.id && draft ? (
        <InputNumber
          size="small"
          min={0}
          aria-label={label}
          value={draft[key]}
          onChange={(v) => patch(key, v)}
          style={{ width: 100 }}
        />
      ) : (
        digits(p[key])
      ),
  });

  const columns: TableColumnsType<ItemPolicy> = [
    {
      title: t('policies.item'),
      key: 'item',
      render: (_, p) => (
        <span>
          <span className="mono">{p.item_code}</span> ·{' '}
          {(i18n.language === 'bn' && p.item_name_bn) || p.item_name_en}
        </span>
      ),
    },
    {
      title: t('policies.allowed'),
      key: 'is_allowed',
      render: (_, p) =>
        editing === p.id && draft ? (
          <Switch
            size="small"
            checked={draft.is_allowed}
            onChange={(v) => patch('is_allowed', v)}
            aria-label={t('policies.allowed')}
          />
        ) : (
          <span className={p.is_allowed ? undefined : 'muted'}>
            {p.is_allowed ? t('yes', { ns: 'common' }) : t('no', { ns: 'common' })}
          </span>
        ),
    },
    num('min_qty', t('policies.min')),
    num('max_qty', t('policies.max')),
    num('reorder_point', t('policies.reorderPoint')),
    num('reorder_qty', t('policies.reorderQty')),
    num('lead_time_days', t('policies.leadTime')),
    // FUTURE(12.1): putaway reads the default location to suggest where received stock goes.
    {
      title: t('policies.defaultLocation'),
      key: 'default_location',
      render: (_, p) =>
        editing === p.id && draft ? (
          <div style={{ minWidth: 160 }}>
            <LocationTreeSelect
              warehouse={warehouse.id}
              value={draft.default_location}
              onChange={(v) => patch('default_location', v)}
            />
          </div>
        ) : p.default_location_code ? (
          <span className="mono">{p.default_location_code}</span>
        ) : (
          '—'
        ),
    },
    {
      title: t('policies.abc'),
      key: 'abc_class',
      render: (_, p) =>
        editing === p.id && draft ? (
          <Select
            size="small"
            allowClear
            style={{ width: 70 }}
            aria-label={t('policies.abc')}
            value={draft.abc_class || undefined}
            onChange={(v) => patch('abc_class', (v ?? '') as Draft['abc_class'])}
            options={ABC_CLASSES.map((c) => ({ value: c, label: c }))}
          />
        ) : (
          p.abc_class || '—'
        ),
    },
  ];
  if (canManage)
    columns.push({
      title: '',
      key: 'actions',
      render: (_, p) =>
        editing === p.id && draft ? (
          <Space>
            <Button
              size="small"
              type="primary"
              loading={actions.update.isPending}
              onClick={async () => {
                if (await run(() => actions.update.mutateAsync({ id: p.id, ...toBody(draft) }))) {
                  setEditing(null);
                  setDraft(null);
                }
              }}
            >
              {t('save', { ns: 'common' })}
            </Button>
            <Button
              size="small"
              onClick={() => {
                setEditing(null);
                setDraft(null);
                setMessage(null);
              }}
            >
              {t('cancel', { ns: 'common' })}
            </Button>
          </Space>
        ) : (
          <Space>
            <Button
              size="small"
              onClick={() => {
                setMessage(null);
                setEditing(p.id);
                setDraft(toDraft(p));
              }}
            >
              {t('edit', { ns: 'common' })}
            </Button>
            <Button
              size="small"
              danger
              onClick={() => void run(() => actions.remove.mutateAsync(p.id))}
            >
              {t('policies.remove')}
            </Button>
          </Space>
        ),
    });

  let body;
  if (policies.isLoading) body = <LoadingState />;
  else if (policies.isError)
    body = (
      <ErrorState
        title={t('policies.errorTitle')}
        text={t('policies.errorText')}
        onRetry={() => void policies.refetch()}
      />
    );
  else if (!policies.data || (policies.data.count === 0 && !search))
    body = (
      <EmptyState
        title={t('policies.emptyTitle')}
        text={canManage ? t('policies.emptyText') : t('policies.emptyReadOnly')}
      />
    );
  else
    body = (
      <Table<ItemPolicy>
        size="small"
        rowKey="id"
        columns={columns}
        dataSource={policies.data.results}
        scroll={{ x: 'max-content' }}
        locale={{ emptyText: t('policies.noMatch') }}
        pagination={{
          current: pageNo,
          pageSize: 20,
          total: policies.data.count,
          showSizeChanger: false,
          onChange: setPageNo,
        }}
        aria-label={t('tabs.policies')}
      />
    );

  return (
    <>
      <div className="tab-actions">
        <Input.Search
          allowClear
          placeholder={t('policies.search')}
          aria-label={t('policies.search')}
          onSearch={(v) => {
            setSearch(v);
            setPageNo(1);
          }}
          style={{ maxWidth: 320 }}
        />
        {canManage && warehouse.is_active && (
          <Button type="primary" onClick={() => setAdding(true)}>
            {t('policies.add')}
          </Button>
        )}
      </div>
      <p className="muted">{t('policies.note')}</p>
      {message && (
        <Alert
          type="error"
          showIcon
          closable
          title={message}
          style={{ marginBottom: 12 }}
          onClose={() => setMessage(null)}
        />
      )}
      {body}
      <TypeRules warehouse={warehouse} canManage={canManage} />
      {adding && <PolicyForm warehouse={warehouse} onClose={() => setAdding(false)} />}
    </>
  );
}

function PolicyForm({ warehouse, onClose }: { warehouse: Warehouse; onClose: () => void }) {
  const { t } = useTranslation('warehouses');
  const [form] = Form.useForm();
  const [problem, setProblem] = useState<string | null>(null);
  const actions = usePolicyActions();
  const qty = (name: (typeof QTY)[number], label: string) => (
    <Form.Item name={name} label={label}>
      <InputNumber min={0} style={{ width: '100%' }} />
    </Form.Item>
  );
  return (
    <Modal
      open
      title={t('policies.newTitle')}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={t('save', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={actions.create.isPending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ is_allowed: true }}
        onFinish={async (v) => {
          setProblem(null);
          const text = (x: unknown) =>
            x === undefined || x === null || x === '' ? null : String(x);
          try {
            await actions.create.mutateAsync({
              item: v.item as string,
              warehouse: warehouse.id,
              is_allowed: Boolean(v.is_allowed),
              min_qty: text(v.min_qty),
              max_qty: text(v.max_qty),
              reorder_point: text(v.reorder_point),
              reorder_qty: text(v.reorder_qty),
              lead_time_days: (v.lead_time_days as number | null | undefined) ?? null,
              default_location: (v.default_location as string | null | undefined) ?? null,
              abc_class: (v.abc_class as ItemPolicy['abc_class'] | undefined) ?? '',
            });
            onClose();
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <Form.Item
          name="item"
          label={t('policies.item')}
          rules={[{ required: true, message: t('form.required', { ns: 'common' }) }]}
        >
          <ItemPicker allowClear={false} />
        </Form.Item>
        <Form.Item name="is_allowed" label={t('policies.allowed')} valuePropName="checked">
          <Switch />
        </Form.Item>
        <div className="form-grid">
          {qty('min_qty', t('policies.min'))}
          {qty('max_qty', t('policies.max'))}
          {qty('reorder_point', t('policies.reorderPoint'))}
          {qty('reorder_qty', t('policies.reorderQty'))}
          <Form.Item name="lead_time_days" label={t('policies.leadTime')}>
            <InputNumber min={0} max={32767} precision={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="abc_class" label={t('policies.abc')}>
            <Select allowClear options={ABC_CLASSES.map((c) => ({ value: c, label: c }))} />
          </Form.Item>
        </div>
        <Form.Item name="default_location" label={t('policies.defaultLocation')}>
          <LocationTreeSelect warehouse={warehouse.id} />
        </Form.Item>
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}

function TypeRules({ warehouse, canManage }: { warehouse: Warehouse; canManage: boolean }) {
  const { t } = useTranslation('warehouses');
  const rules = useTypeRules(warehouse.id);
  const actions = useRuleActions();
  const [type, setType] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const run = async (work: () => Promise<unknown>) => {
    setMessage(null);
    try {
      await work();
    } catch (error) {
      setMessage(error instanceof ApiError ? error.localized() : t('locations.failed'));
    }
  };
  const rows = rules.data?.results ?? [];
  return (
    <section aria-label={t('rules.title')}>
      <h3 className="section-title">{t('rules.title')}</h3>
      <p className="muted">{t('rules.note')}</p>
      {message && (
        <Alert
          type="error"
          showIcon
          closable
          title={message}
          style={{ marginBottom: 12 }}
          onClose={() => setMessage(null)}
        />
      )}
      {canManage && warehouse.is_active && (
        <Space wrap style={{ marginBottom: 12 }}>
          <div style={{ minWidth: 220 }}>
            <ItemTypeSelect value={type} onChange={setType} placeholder={t('rules.choose')} />
          </div>
          <Button
            disabled={!type}
            onClick={() =>
              type &&
              void run(async () => {
                await actions.create.mutateAsync({
                  item_type: type,
                  warehouse: warehouse.id,
                  is_allowed: false,
                });
                setType(null);
              })
            }
          >
            {t('rules.block')}
          </Button>
        </Space>
      )}
      {rules.isLoading ? (
        <LoadingState />
      ) : rules.isError ? (
        <ErrorState title={t('rules.errorTitle')} onRetry={() => void rules.refetch()} />
      ) : rows.length === 0 ? (
        <EmptyState title={t('rules.emptyTitle')} text={t('rules.emptyText')} />
      ) : (
        <Table<TypeRule>
          size="small"
          rowKey="id"
          pagination={false}
          dataSource={rows}
          scroll={{ x: 'max-content' }}
          columns={[
            {
              title: t('rules.type'),
              key: 'type',
              render: (_, r) => (
                <span>
                  <span className="mono">{r.item_type_code}</span> · {r.item_type_name_en}
                </span>
              ),
            },
            {
              title: t('policies.allowed'),
              key: 'allowed',
              render: (_, r) =>
                canManage ? (
                  <Switch
                    size="small"
                    checked={r.is_allowed}
                    aria-label={`${r.item_type_code} ${t('policies.allowed')}`}
                    onChange={(v) =>
                      void run(() => actions.update.mutateAsync({ id: r.id, is_allowed: v }))
                    }
                  />
                ) : r.is_allowed ? (
                  t('yes', { ns: 'common' })
                ) : (
                  t('no', { ns: 'common' })
                ),
            },
            ...(canManage
              ? [
                  {
                    title: '',
                    key: 'remove',
                    render: (_: unknown, r: TypeRule) => (
                      <Button
                        size="small"
                        danger
                        onClick={() => void run(() => actions.remove.mutateAsync(r.id))}
                      >
                        {t('policies.remove')}
                      </Button>
                    ),
                  },
                ]
              : []),
          ]}
          aria-label={t('rules.title')}
        />
      )}
    </section>
  );
}
