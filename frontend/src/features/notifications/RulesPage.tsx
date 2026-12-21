import {
  Alert,
  Button,
  Checkbox,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Switch,
  Tabs,
} from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { CHANNELS, useEventTypes, useRuleActions } from '@/api/notifications';
import type { Channel, Delivery, EventType, Recipients, Rule } from '@/api/notifications';
import { useAllRows, usePagedList } from '@/api/paged';
import type { Role } from '@/api/rbac';
import type { UserRow } from '@/api/accounts';
import { DataTable } from '@/components/DataTable';
import { formatDateTime } from '@/components/datetime';
import { applyServerErrors, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { useListState } from '@/components/useListState';
import { TemplatesTab } from './TemplatesTab';

function useEventName() {
  const { i18n } = useTranslation();
  const types = useEventTypes();
  return (code: string) => {
    const found = types.data?.find((e) => e.code === code);
    if (!found) return code;
    return i18n.language === 'bn' ? found.name_bn : found.name_en;
  };
}

/** Notification rules, the organization's wording and the e-mail delivery log. */
export default function RulesPage() {
  const { t } = useTranslation('notifications');
  return (
    <>
      <PageHead title={t('rules.title')} note={t('rules.note')} />
      <div className="card">
        <Tabs
          items={[
            { key: 'rules', label: t('rules.tab'), children: <RulesTab /> },
            { key: 'templates', label: t('templates.tab'), children: <TemplatesTab /> },
            { key: 'deliveries', label: t('deliveries.tab'), children: <DeliveriesTab /> },
          ]}
        />
      </div>
    </>
  );
}
export { RulesPage as Component };

function RulesTab() {
  const { t } = useTranslation('notifications');
  const list = useListState({});
  const rules = usePagedList<Rule>(
    'notification-rules',
    '/api/v1/notification-rules/',
    list.params,
  );
  const actions = useRuleActions();
  const eventName = useEventName();
  const [dialog, setDialog] = useState<{ rule: Rule | null } | null>(null);

  const recipientText = (r: Recipients) =>
    [
      r.event_user ? t('rules.eventUser') : '',
      ...(r.roles ?? []),
      ...(r.warehouse_roles ?? []),
      r.users?.length ? t('rules.userCount', { count: r.users.length }) : '',
      ...(r.emails ?? []),
    ]
      .filter(Boolean)
      .join(', ');

  const columns: TableColumnsType<Rule> = [
    { title: t('rules.name'), dataIndex: 'name', key: 'name', sorter: true },
    {
      title: t('rules.event'),
      key: 'event_type',
      sorter: true,
      render: (_, rule) => eventName(rule.event_type),
    },
    {
      title: t('rules.channels'),
      key: 'channels',
      render: (_, rule) => rule.channels.map((c) => t(`channel.${c}`)).join(', '),
    },
    {
      title: t('rules.recipients'),
      key: 'recipients',
      render: (_, r) => recipientText(r.recipients),
    },
    {
      title: t('rules.on'),
      key: 'is_active',
      render: (_, rule) => (
        <Switch
          size="small"
          aria-label={t('rules.switch', { name: rule.name })}
          checked={rule.is_active}
          onChange={(active) => actions.setActive.mutate({ id: rule.id, active })}
        />
      ),
    },
    {
      title: '',
      key: 'actions',
      render: (_, rule) => (
        <Button size="small" onClick={() => setDialog({ rule })}>
          {t('edit', { ns: 'common' })}
        </Button>
      ),
    },
  ];

  return (
    <>
      <div className="card-head">
        <span />
        <Button type="primary" onClick={() => setDialog({ rule: null })}>
          {t('rules.add')}
        </Button>
      </div>
      <DataTable<Rule>
        caption={t('rules.title')}
        rowKey={(r) => r.id}
        columns={columns}
        rows={rules.data?.results}
        total={rules.data?.count ?? 0}
        state={list.table}
        onChange={list.setTable}
        loading={rules.isLoading || rules.isFetching}
        error={rules.error}
        onRetry={() => void rules.refetch()}
        emptyTitle={t('rules.emptyTitle')}
        emptyText={t('rules.emptyText')}
      />
      {dialog && <RuleModal rule={dialog.rule} onClose={() => setDialog(null)} />}
    </>
  );
}

interface RuleForm {
  event_type: string;
  name: string;
  channels: Channel[];
  event_user?: boolean;
  roles?: string[];
  warehouse_roles?: string[];
  users?: string[];
  emails?: string[];
  throttle_minutes: number;
}

function RuleModal({ rule, onClose }: { rule: Rule | null; onClose: () => void }) {
  const { t, i18n } = useTranslation('notifications');
  const types = useEventTypes();
  const roles = useAllRows<Role>('roles', '/api/v1/roles/');
  const users = useAllRows<UserRow>('users', '/api/v1/users/');
  const actions = useRuleActions();
  const [form] = Form.useForm<RuleForm>();
  const [problem, setProblem] = useState<string | null>(null);
  const code = Form.useWatch('event_type', form) ?? rule?.event_type;
  const selected: EventType | undefined = types.data?.find((e) => e.code === code);
  const bn = i18n.language === 'bn';

  const submit = async () => {
    const values = await form.validateFields().catch(() => null);
    if (!values) return;
    setProblem(null);
    const recipients: Recipients = selected?.subject_only
      ? { event_user: values.event_user }
      : {
          event_user: values.event_user,
          roles: values.roles,
          warehouse_roles: values.warehouse_roles,
          users: values.users,
          emails: values.emails,
        };
    const body = {
      name: values.name,
      channels: values.channels,
      recipients,
      throttle_minutes: values.throttle_minutes ?? 0,
    };
    try {
      if (rule) await actions.update.mutateAsync({ id: rule.id, ...body });
      else await actions.create.mutateAsync({ event_type: values.event_type, ...body });
      onClose();
    } catch (error) {
      setProblem(applyServerErrors(form, error));
    }
  };

  const roleOptions = (roles.data?.results ?? []).map((r) => ({
    value: r.code,
    label: (bn && r.name_bn) || r.name_en,
  }));

  return (
    <Modal
      open
      title={rule ? t('rules.editTitle') : t('rules.add')}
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
          rule
            ? {
                event_type: rule.event_type,
                name: rule.name,
                channels: rule.channels,
                throttle_minutes: rule.throttle_minutes,
                ...rule.recipients,
              }
            : { channels: ['IN_APP'], throttle_minutes: 0 }
        }
      >
        <Form.Item name="event_type" label={t('rules.event')} rules={[{ required: true }]}>
          <Select
            disabled={rule !== null}
            loading={types.isLoading}
            options={(types.data ?? []).map((e) => ({
              value: e.code,
              label: bn ? e.name_bn : e.name_en,
            }))}
          />
        </Form.Item>
        <Form.Item name="name" label={t('rules.name')} rules={[required(t)]}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="channels" label={t('rules.channels')} rules={[{ required: true }]}>
          <Checkbox.Group options={CHANNELS.map((c) => ({ value: c, label: t(`channel.${c}`) }))} />
        </Form.Item>
        <Form.Item
          name="event_user"
          valuePropName="checked"
          extra={selected?.subject_only ? t('rules.privateHint') : undefined}
        >
          <Checkbox>{t('rules.eventUser')}</Checkbox>
        </Form.Item>
        {!selected?.subject_only && (
          <>
            <Form.Item name="roles" label={t('rules.roles')} extra={t('rules.rolesHint')}>
              <Select mode="multiple" optionFilterProp="label" options={roleOptions} />
            </Form.Item>
            <Form.Item
              name="warehouse_roles"
              label={t('rules.warehouseRoles')}
              extra={t('rules.warehouseRolesHint')}
            >
              <Select mode="multiple" optionFilterProp="label" options={roleOptions} />
            </Form.Item>
            <Form.Item name="users" label={t('rules.users')}>
              <Select
                mode="multiple"
                optionFilterProp="label"
                options={(users.data?.results ?? []).map((u) => ({
                  value: u.id,
                  label: u.display_name || u.username,
                }))}
              />
            </Form.Item>
            <Form.Item name="emails" label={t('rules.emails')}>
              <Select mode="tags" open={false} suffixIcon={null} tokenSeparators={[',', ' ']} />
            </Form.Item>
          </>
        )}
        <Form.Item
          name="throttle_minutes"
          label={t('rules.throttle')}
          extra={t('rules.throttleHint')}
        >
          <InputNumber min={0} max={43200} precision={0} style={{ width: '100%' }} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

function DeliveriesTab() {
  const { t, i18n } = useTranslation('notifications');
  const list = useListState<{ status?: string }>({});
  const rows = usePagedList<Delivery>(
    'notification-deliveries',
    '/api/v1/notification-deliveries/',
    list.params,
  );
  const eventName = useEventName();
  const statuses = ['QUEUED', 'SENT', 'FAILED', 'SKIPPED'];
  return (
    <>
      <div className="filter-bar">
        <Select
          allowClear
          placeholder={t('deliveries.status')}
          aria-label={t('deliveries.status')}
          value={list.filters.status}
          onChange={(v) => list.setFilter('status', v)}
          style={{ minWidth: 160 }}
          options={statuses.map((value) => ({ value, label: t(`deliveries.is.${value}`) }))}
        />
      </div>
      <DataTable<Delivery>
        caption={t('deliveries.tab')}
        rowKey={(d) => d.id}
        columns={[
          {
            title: t('deliveries.when'),
            key: 'created_at',
            sorter: true,
            render: (_, d) => formatDateTime(d.created_at, i18n.language),
          },
          { title: t('rules.event'), key: 'event_type', render: (_, d) => eventName(d.event_type) },
          { title: t('deliveries.to'), dataIndex: 'recipient', key: 'recipient' },
          {
            title: t('deliveries.status'),
            key: 'status',
            render: (_, d) => t(`deliveries.is.${d.status}`),
          },
          { title: t('deliveries.problem'), key: 'error', render: (_, d) => d.error || '—' },
        ]}
        rows={rows.data?.results}
        total={rows.data?.count ?? 0}
        state={list.table}
        onChange={list.setTable}
        loading={rows.isLoading || rows.isFetching}
        error={rows.error}
        onRetry={() => void rows.refetch()}
        emptyTitle={t('deliveries.emptyTitle')}
      />
    </>
  );
}
