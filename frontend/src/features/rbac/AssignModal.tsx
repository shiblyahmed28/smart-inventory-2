import { Alert, Form, Input, Modal, Select } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { UserRow } from '@/api/accounts';
import type { Role } from '@/api/rbac';
import { useAssignmentActions } from '@/api/rbac';
import { useAllRows } from '@/api/paged';
import { applyServerErrors } from '@/components/formHelpers';
import { UnitSelect } from '@/components/UnitSelect';
import { WarehousePicker } from '@/components/WarehousePicker';

/** Assign a role to a user. Fix the user (user detail) or the role (role editor) and pick the other. */
interface Props {
  open: boolean;
  user?: Pick<UserRow, 'id' | 'username' | 'display_name'>;
  role?: Pick<Role, 'id' | 'name_en' | 'name_bn'>;
  onClose: () => void;
}

export function AssignModal(props: Props) {
  return props.open ? <AssignDialog {...props} /> : null; // fresh form state every time it opens
}

function AssignDialog({ open, user, role, onClose }: Props) {
  const { t, i18n } = useTranslation('rbac');
  const [form] = Form.useForm();
  const [problem, setProblem] = useState<string | null>(null);
  const actions = useAssignmentActions();
  const users = useAllRows<UserRow>('users', '/api/v1/users/', {}, !user);
  const roles = useAllRows<Role>('roles', '/api/v1/roles/', { is_active: true }, !role);
  const mode = Form.useWatch('scope_mode', form) as string | undefined;

  const roleName = (r: { name_en: string; name_bn: string }) =>
    (i18n.language === 'bn' && r.name_bn) || r.name_en;

  return (
    <Modal
      open={open}
      title={t('assign.title')}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={t('assign.ok')}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={actions.create.isPending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ scope_mode: 'ORGANIZATION', user: user?.id, role: role?.id }}
        onFinish={async (values) => {
          setProblem(null);
          try {
            await actions.create.mutateAsync({
              user: values.user,
              role: values.role,
              scope_mode: values.scope_mode,
              org_unit: values.scope_mode === 'ORG_UNIT' ? values.org_unit : null,
              warehouses: values.scope_mode === 'WAREHOUSES' ? values.warehouses : undefined,
              extra_warehouses:
                values.scope_mode === 'ORG_UNIT' ? values.extra_warehouses : undefined,
              excluded_warehouses:
                values.scope_mode === 'ORG_UNIT' ? values.excluded_warehouses : undefined,
              valid_to: values.valid_to || null,
              reason: values.reason || undefined,
            });
            onClose();
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <Form.Item
          name="user"
          label={t('assign.user')}
          rules={[{ required: true, message: t('form.required', { ns: 'common' }) }]}
        >
          {user ? (
            <Select
              disabled
              options={[
                {
                  value: user.id,
                  label: `${user.display_name || user.username} (${user.username})`,
                },
              ]}
            />
          ) : (
            <Select
              showSearch
              optionFilterProp="label"
              loading={users.isLoading}
              options={(users.data?.results ?? []).map((u) => ({
                value: u.id,
                label: `${u.display_name || u.username} (${u.username})`,
              }))}
            />
          )}
        </Form.Item>
        <Form.Item
          name="role"
          label={t('assign.role')}
          rules={[{ required: true, message: t('form.required', { ns: 'common' }) }]}
        >
          {role ? (
            <Select disabled options={[{ value: role.id, label: roleName(role) }]} />
          ) : (
            <Select
              showSearch
              optionFilterProp="label"
              loading={roles.isLoading}
              options={(roles.data?.results ?? []).map((r) => ({
                value: r.id,
                label: roleName(r),
              }))}
            />
          )}
        </Form.Item>
        <Form.Item name="scope_mode" label={t('assign.scope')}>
          <Select
            options={(['ORGANIZATION', 'ORG_UNIT', 'WAREHOUSES'] as const).map((v) => ({
              value: v,
              label: t(`scope.${v}`),
            }))}
          />
        </Form.Item>
        {mode === 'ORG_UNIT' && (
          <Form.Item
            name="org_unit"
            label={t('assign.unit')}
            rules={[{ required: true, message: t('form.required', { ns: 'common' }) }]}
          >
            <UnitSelect allowClear={false} />
          </Form.Item>
        )}
        {mode === 'ORG_UNIT' && (
          <>
            <Form.Item
              name="extra_warehouses"
              label={t('assign.extraWarehouses')}
              extra={t('assign.extraHint')}
            >
              <WarehousePicker multiple />
            </Form.Item>
            <Form.Item
              name="excluded_warehouses"
              label={t('assign.excludedWarehouses')}
              extra={t('assign.excludedHint')}
            >
              <WarehousePicker multiple />
            </Form.Item>
          </>
        )}
        {mode === 'WAREHOUSES' && (
          <Form.Item
            name="warehouses"
            label={t('assign.warehouses')}
            extra={t('assign.warehousesHint')}
            rules={[
              {
                required: true,
                type: 'array',
                min: 1,
                message: t('assign.warehousesRequired'),
              },
            ]}
          >
            <WarehousePicker multiple allowClear={false} />
          </Form.Item>
        )}
        <Form.Item name="valid_to" label={t('assign.validTo')}>
          <Input type="date" min={new Date().toISOString().slice(0, 10)} />
        </Form.Item>
        <Form.Item name="reason" label={t('assign.reason')}>
          <Input maxLength={200} />
        </Form.Item>
        <Alert type="info" showIcon title={t('assign.grantNote')} />
        {problem && <Alert type="error" showIcon title={problem} style={{ marginTop: 12 }} />}
      </Form>
    </Modal>
  );
}
