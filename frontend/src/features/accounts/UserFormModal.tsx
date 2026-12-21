import { Alert, Checkbox, Form, Input, Modal } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useUserActions } from '@/api/accounts';
import type { UserRow } from '@/api/accounts';
import { applyServerErrors, emailRule, required } from '@/components/formHelpers';
import { UnitSelect } from '@/components/UnitSelect';

/** Create a user (Keycloak e-mails the link to set the first password) or edit one. Never shows a password. */
interface Props {
  open: boolean;
  user?: UserRow;
  onClose: (saved?: UserRow) => void;
}

export function UserFormModal(props: Props) {
  return props.open ? <UserFormDialog {...props} /> : null; // fresh form state every time it opens
}

function UserFormDialog({ open, user, onClose }: Props) {
  const { t } = useTranslation('accounts');
  const [form] = Form.useForm();
  const actions = useUserActions();
  const [problem, setProblem] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);

  return (
    <Modal
      open={open}
      title={user ? t('form.editTitle') : t('form.createTitle')}
      onCancel={() => onClose()}
      onOk={() => form.submit()}
      okText={user ? t('save', { ns: 'common' }) : t('create', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={actions.create.isPending || actions.update.isPending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={user ?? { send_invite: true }}
        onFinish={async (values) => {
          setProblem(null);
          try {
            if (user) {
              const saved = await actions.update.mutateAsync({
                id: user.id,
                email: values.email,
                display_name: values.display_name,
                designation: values.designation ?? '',
                phone: values.phone ?? '',
                org_unit: values.org_unit ?? null,
              });
              onClose(saved);
            } else {
              const created = await actions.create.mutateAsync({
                username: values.username,
                email: values.email,
                display_name: values.display_name,
                designation: values.designation || undefined,
                phone: values.phone || undefined,
                org_unit: values.org_unit ?? null,
                send_invite: values.send_invite,
              });
              if (!created.invite_sent) {
                setWarning(t('form.inviteFailed'));
                return;
              }
              onClose(created);
            }
          } catch (error) {
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        <Form.Item
          name="username"
          label={t('username')}
          rules={[required(t)]}
          extra={user ? t('form.usernameFixed') : undefined}
        >
          <Input maxLength={64} disabled={Boolean(user)} autoComplete="off" />
        </Form.Item>
        <Form.Item name="display_name" label={t('displayName')} rules={[required(t)]}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="email" label={t('email')} rules={[required(t), emailRule(t)]}>
          <Input maxLength={254} type="email" autoComplete="off" />
        </Form.Item>
        <Form.Item name="designation" label={t('designation')}>
          <Input maxLength={150} />
        </Form.Item>
        <Form.Item name="phone" label={t('phone')}>
          <Input maxLength={30} />
        </Form.Item>
        <Form.Item name="org_unit" label={t('orgUnit')}>
          <UnitSelect />
        </Form.Item>
        {!user && (
          <Form.Item name="send_invite" valuePropName="checked" extra={t('form.inviteNote')}>
            <Checkbox>{t('form.sendInvite')}</Checkbox>
          </Form.Item>
        )}
        {warning && (
          <Alert
            type="warning"
            showIcon
            title={warning}
            action={<a onClick={() => onClose()}>{t('close', { ns: 'common' })}</a>}
          />
        )}
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}
