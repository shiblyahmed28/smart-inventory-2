import { Alert, Button, Form, Input, Modal, Select, Space } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { PARTY_TYPES, localName, useMasterActions } from '@/api/masterdata';
import type { Party, PartyType } from '@/api/masterdata';
import { usePagedList } from '@/api/paged';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { FilterBar } from '@/components/FilterBar';
import { applyServerErrors, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { RemotePicker } from '@/components/RemotePicker';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { UnitSelect } from '@/components/UnitSelect';
import { useListState } from '@/components/useListState';

const LINKED_TYPES: PartyType[] = ['USER', 'EMPLOYEE', 'DEPARTMENT', 'OFFICE'];

/** Receivers and customers of every kind. A party linked to a user, employee or unit shows that record's current
 * name; the others carry their own. */
export default function PartiesPage() {
  const { t, i18n } = useTranslation('masterdata');
  const can = useCan();
  const canManage = can('masterdata.party.manage');
  const list = useListState<{ party_type?: string; is_active?: string }>({});
  const parties = usePagedList<Party>('parties', '/api/v1/parties/', list.params);
  const actions = useMasterActions('parties');
  const [dialog, setDialog] = useState<{ party?: Party } | null>(null);

  const columns: TableColumnsType<Party> = [
    {
      title: t('parties.type'),
      key: 'party_type',
      sorter: true,
      render: (_, p) => t(`parties.types.${p.party_type}`),
    },
    {
      title: t('name'),
      key: 'name_en',
      sorter: true,
      render: (_, p) => localName(p, i18n.language),
    },
    {
      title: t('parties.linked'),
      key: 'is_linked',
      render: (_, p) => (p.is_linked ? t('yes', { ns: 'common' }) : '—'),
    },
    { title: t('phone'), dataIndex: 'phone', key: 'phone' },
    { title: t('email'), dataIndex: 'email', key: 'email' },
    { title: t('address'), dataIndex: 'address', key: 'address' },
    {
      title: t('status'),
      key: 'is_active',
      render: (_, p) => <StatusTag status={activeStatus(p.is_active)} />,
    },
    {
      title: '',
      key: 'actions',
      render: (_, p) =>
        canManage && (
          <Space>
            <Button size="small" onClick={() => setDialog({ party: p })}>
              {t('edit', { ns: 'common' })}
            </Button>
            {p.is_active ? (
              <Button size="small" danger onClick={() => actions.deactivate.mutate(p.id)}>
                {t('deactivate', { ns: 'common' })}
              </Button>
            ) : (
              <Button size="small" onClick={() => actions.reactivate.mutate(p.id)}>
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
        title={t('parties.title')}
        note={t('parties.note')}
        actions={
          canManage && (
            <Button type="primary" onClick={() => setDialog({})}>
              {t('parties.new')}
            </Button>
          )
        }
      />
      <div className="card">
        <FilterBar
          search={list.search}
          onSearch={list.setSearch}
          onReset={list.reset}
          searchLabel={t('parties.search')}
        >
          <Select
            allowClear
            placeholder={t('parties.type')}
            aria-label={t('parties.type')}
            value={list.filters.party_type}
            onChange={(v) => list.setFilter('party_type', v)}
            style={{ minWidth: 180 }}
            options={PARTY_TYPES.map((v) => ({ value: v, label: t(`parties.types.${v}`) }))}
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
        <DataTable<Party>
          caption={t('parties.title')}
          rowKey={(p) => p.id}
          columns={columns}
          rows={parties.data?.results}
          total={parties.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={parties.isLoading || parties.isFetching}
          error={parties.error}
          onRetry={() => void parties.refetch()}
          emptyTitle={t('parties.emptyTitle')}
          emptyText={canManage ? t('parties.emptyText') : undefined}
          hiddenByDefault={['email', 'address']}
        />
      </div>
      {dialog && <PartyForm party={dialog.party} onClose={() => setDialog(null)} />}
    </>
  );
}
export { PartiesPage as Component };

function PartyForm({ party, onClose }: { party?: Party; onClose: () => void }) {
  const { t } = useTranslation('masterdata');
  const [form] = Form.useForm();
  const actions = useMasterActions('parties');
  const [problem, setProblem] = useState<string | null>(null);
  const kind: PartyType | undefined = Form.useWatch('party_type', form) ?? party?.party_type;
  const linkedType = kind !== undefined && LINKED_TYPES.includes(kind);
  const ownNames = party ? !party.is_linked : !(kind === 'USER' || kind === 'EMPLOYEE');
  const showsLinkedNote = party ? party.is_linked : kind === 'USER' || kind === 'EMPLOYEE';
  return (
    <Modal
      open
      title={party ? t('parties.edit') : t('parties.new')}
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
        initialValues={party ?? { party_type: 'CUSTOMER' }}
        onFinish={async (values) => {
          setProblem(null);
          try {
            if (party) {
              const body: Record<string, unknown> = {
                address: values.address ?? '',
                notes: values.notes ?? '',
              };
              if (!party.is_linked)
                Object.assign(body, {
                  name_en: values.name_en,
                  name_bn: values.name_bn ?? '',
                  phone: values.phone ?? '',
                  email: values.email ?? '',
                });
              await actions.update.mutateAsync({ id: party.id, ...body });
            } else {
              const linked = values.party_type === 'USER' || values.party_type === 'EMPLOYEE';
              await actions.create.mutateAsync({
                party_type: values.party_type,
                user: values.user ?? undefined,
                employee: values.employee ?? undefined,
                org_unit: values.org_unit ?? undefined,
                ...(linked
                  ? {}
                  : {
                      name_en: values.name_en,
                      name_bn: values.name_bn ?? '',
                      phone: values.phone ?? '',
                      email: values.email ?? '',
                    }),
                address: values.address ?? '',
                notes: values.notes ?? '',
              });
            }
            onClose();
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <Form.Item
          name="party_type"
          label={t('parties.type')}
          extra={party ? t('parties.typeFixed') : undefined}
        >
          <Select
            disabled={Boolean(party)}
            options={PARTY_TYPES.map((v) => ({ value: v, label: t(`parties.types.${v}`) }))}
          />
        </Form.Item>
        {!party && kind === 'USER' && (
          <Form.Item name="user" label={t('parties.user')} rules={[required(t)]}>
            <RemotePicker<{ id: string; display_name: string; username: string }>
              resource="users"
              emptyKey="userPicker"
              label={(u) => `${u.display_name || u.username} (${u.username})`}
            />
          </Form.Item>
        )}
        {!party && kind === 'EMPLOYEE' && (
          <Form.Item name="employee" label={t('parties.employee')} rules={[required(t)]}>
            <RemotePicker<{
              id: string;
              employee_no: string;
              name_en: string;
              name_bn: string;
            }>
              resource="employees"
              emptyKey="employeePicker"
              label={(e, language) =>
                `${e.employee_no} · ${(language === 'bn' && e.name_bn) || e.name_en}`
              }
            />
          </Form.Item>
        )}
        {!party && (kind === 'DEPARTMENT' || kind === 'OFFICE') && (
          <Form.Item name="org_unit" label={t('parties.unit')} extra={t('parties.unitHint')}>
            <UnitSelect />
          </Form.Item>
        )}
        {showsLinkedNote && <Alert type="info" showIcon title={t('parties.linkedNote')} />}
        {ownNames && (
          <>
            <Form.Item name="name_en" label={t('nameEn')} rules={[required(t)]}>
              <Input maxLength={200} />
            </Form.Item>
            <Form.Item name="name_bn" label={t('nameBn')}>
              <Input maxLength={200} lang="bn" />
            </Form.Item>
            <div className="form-grid">
              <Form.Item name="phone" label={t('phone')}>
                <Input maxLength={30} />
              </Form.Item>
              <Form.Item
                name="email"
                label={t('email')}
                rules={[{ type: 'email', message: t('form.email', { ns: 'common' }) }]}
              >
                <Input maxLength={254} type="email" />
              </Form.Item>
            </div>
          </>
        )}
        <Form.Item name="address" label={t('address')}>
          <Input.TextArea rows={2} />
        </Form.Item>
        <Form.Item name="notes" label={t('parties.notes')}>
          <Input.TextArea rows={2} />
        </Form.Item>
        {linkedType && !party && kind !== 'USER' && kind !== 'EMPLOYEE' && (
          <div className="muted">{t('parties.unitNote')}</div>
        )}
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}
