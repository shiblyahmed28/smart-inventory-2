import { Alert, Button, Form, Input, Modal, Select, Space } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useEmployeeActions } from '@/api/accounts';
import type { Employee } from '@/api/accounts';
import { usePagedList } from '@/api/paged';
import { useCan } from '@/auth/useCan';
import { DataTable } from '@/components/DataTable';
import { FilterBar } from '@/components/FilterBar';
import { applyServerErrors, emailRule, required } from '@/components/formHelpers';
import { PageHead } from '@/components/PageHead';
import { PermissionGate } from '@/components/PermissionGate';
import { StatusTag, activeStatus } from '@/components/StatusTag';
import { UnitSelect } from '@/components/UnitSelect';
import { useListState } from '@/components/useListState';
import { EmployeeCustody } from '@/features/workflow/custody/EmployeeCustody';

/** Employees (people who may receive stock, with or without a login). */
export default function EmployeesPage() {
  const { t, i18n } = useTranslation('accounts');
  const can = useCan();
  const canManage = can('users.employee.manage');
  const list = useListState<{ is_active?: string }>({});
  const employees = usePagedList<Employee>('employees', '/api/v1/employees/', list.params);
  const actions = useEmployeeActions();
  const [dialog, setDialog] = useState<{ employee?: Employee } | null>(null);
  const [holding, setHolding] = useState<Employee | null>(null);
  const seesCustody = can('workflow.custody.clearance');

  const columns: TableColumnsType<Employee> = [
    { title: t('employees.no'), dataIndex: 'employee_no', key: 'employee_no', sorter: true },
    {
      title: t('employees.name'),
      key: 'name_en',
      sorter: true,
      render: (_, e) => (i18n.language === 'bn' && e.name_bn) || e.name_en,
    },
    { title: t('designation'), dataIndex: 'designation', key: 'designation' },
    { title: t('phone'), dataIndex: 'phone', key: 'phone' },
    { title: t('email'), dataIndex: 'email', key: 'email' },
    {
      title: t('employees.hasLogin'),
      key: 'user',
      render: (_, e) => (e.user ? t('yes', { ns: 'common' }) : '—'),
    },
    {
      title: t('status'),
      key: 'is_active',
      render: (_, e) => <StatusTag status={activeStatus(e.is_active)} />,
    },
    {
      title: '',
      key: 'actions',
      render: (_, e) => (
        <Space wrap>
          {seesCustody && (
            <Button size="small" onClick={() => setHolding(e)}>
              {t('employees.custody')}
            </Button>
          )}
          {canManage && (
            <>
              <Button size="small" onClick={() => setDialog({ employee: e })}>
                {t('edit', { ns: 'common' })}
              </Button>
              {e.is_active ? (
                <Button size="small" danger onClick={() => actions.deactivate.mutate(e.id)}>
                  {t('deactivate', { ns: 'common' })}
                </Button>
              ) : (
                <Button size="small" onClick={() => actions.reactivate.mutate(e.id)}>
                  {t('reactivate', { ns: 'common' })}
                </Button>
              )}
            </>
          )}
        </Space>
      ),
    },
  ];

  return (
    <>
      <PageHead
        title={t('employees.title')}
        note={t('employees.note')}
        actions={
          <PermissionGate permission="users.employee.manage">
            <Button type="primary" onClick={() => setDialog({})}>
              {t('employees.new')}
            </Button>
          </PermissionGate>
        }
      />
      <div className="card">
        <FilterBar
          search={list.search}
          onSearch={list.setSearch}
          onReset={list.reset}
          searchLabel={t('employees.search')}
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
        <DataTable<Employee>
          caption={t('employees.title')}
          rowKey={(e) => e.id}
          columns={columns}
          rows={employees.data?.results}
          total={employees.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={employees.isLoading || employees.isFetching}
          error={employees.error}
          onRetry={() => void employees.refetch()}
          emptyTitle={t('employees.emptyTitle')}
          emptyText={canManage ? t('employees.emptyText') : undefined}
          hiddenByDefault={['email']}
        />
      </div>
      <EmployeeModal dialog={dialog} onClose={() => setDialog(null)} />
      {holding && (
        <EmployeeCustody
          employee={holding.id}
          name={(i18n.language === 'bn' && holding.name_bn) || holding.name_en}
          onClose={() => setHolding(null)}
        />
      )}
    </>
  );
}
export { EmployeesPage as Component };

type EmployeeDialog = { employee?: Employee } | null;

function EmployeeModal(props: { dialog: EmployeeDialog; onClose: () => void }) {
  return props.dialog ? <EmployeeForm {...props} /> : null; // fresh form state every time it opens
}

function EmployeeForm({ dialog, onClose }: { dialog: EmployeeDialog; onClose: () => void }) {
  const { t } = useTranslation('accounts');
  const [form] = Form.useForm();
  const actions = useEmployeeActions();
  const [problem, setProblem] = useState<string | null>(null);
  const employee = dialog?.employee;
  return (
    <Modal
      open={dialog !== null}
      title={employee ? t('employees.edit') : t('employees.new')}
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
        initialValues={employee}
        onFinish={async (values) => {
          setProblem(null);
          const body = {
            name_en: values.name_en,
            name_bn: values.name_bn ?? '',
            designation: values.designation ?? '',
            phone: values.phone ?? '',
            email: values.email ?? '',
            org_unit: values.org_unit ?? null,
          };
          try {
            if (employee) await actions.update.mutateAsync({ id: employee.id, ...body });
            else await actions.create.mutateAsync({ employee_no: values.employee_no, ...body });
            onClose();
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <Form.Item
          name="employee_no"
          label={t('employees.no')}
          rules={[required(t)]}
          extra={employee ? t('employees.noFixed') : undefined}
        >
          <Input maxLength={30} disabled={Boolean(employee)} />
        </Form.Item>
        <Form.Item name="name_en" label={t('nameEn')} rules={[required(t)]}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="name_bn" label={t('nameBn')}>
          <Input maxLength={200} lang="bn" />
        </Form.Item>
        <Form.Item name="designation" label={t('designation')}>
          <Input maxLength={150} />
        </Form.Item>
        <Form.Item name="org_unit" label={t('orgUnit')}>
          <UnitSelect />
        </Form.Item>
        <Form.Item name="phone" label={t('phone')}>
          <Input maxLength={30} />
        </Form.Item>
        <Form.Item name="email" label={t('email')} rules={[emailRule(t)]}>
          <Input maxLength={254} type="email" />
        </Form.Item>
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}
