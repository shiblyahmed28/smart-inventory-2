import { Modal, Select } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useAllRows } from '@/api/paged';
import type { Role } from '@/api/rbac';

/** Choose the role whose default this layout becomes. */
export function RoleLayoutDialog({
  busy,
  onSave,
  onClose,
}: {
  busy: boolean;
  onSave: (role: string) => void;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('analytics');
  const roles = useAllRows<Role>('roles', '/api/v1/roles/');
  const [role, setRole] = useState<string>();
  return (
    <Modal
      open
      title={t('roleTitle')}
      okText={t('save')}
      okButtonProps={{ disabled: !role }}
      cancelText={t('cancel')}
      confirmLoading={busy}
      onOk={() => role && onSave(role)}
      onCancel={onClose}
    >
      <p className="muted">{t('roleNote')}</p>
      <Select
        style={{ width: '100%' }}
        aria-label={t('role')}
        placeholder={t('role')}
        loading={roles.isLoading}
        status={roles.isError ? 'error' : undefined}
        value={role}
        onChange={setRole}
        options={(roles.data?.results ?? []).map((r) => ({
          value: r.id,
          label: (i18n.language === 'bn' && r.name_bn) || r.name_en,
        }))}
      />
    </Modal>
  );
}
