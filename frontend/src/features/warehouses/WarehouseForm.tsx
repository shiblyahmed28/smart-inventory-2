import { Alert, Form, Input, Modal, Select } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useCustomFields } from '@/api/masterdata';
import { OPERATIONAL_STATUSES, WAREHOUSE_TYPES, useWarehouseActions } from '@/api/warehouses';
import type { Warehouse, WarehouseInput } from '@/api/warehouses';
import { applyServerErrors, required } from '@/components/formHelpers';
import { UnitSelect } from '@/components/UnitSelect';
import { CustomFieldInputs, customFieldBody } from '@/features/masterdata/CustomFieldInputs';

interface Props {
  /** The warehouse to change; none = a new one. */
  editing?: Warehouse;
  onClose: () => void;
  onSaved?: (warehouse: Warehouse) => void;
}

/** Create or change a warehouse. The code is fixed once created (the API never changes it). */
export function WarehouseForm({ editing, onClose, onSaved }: Props) {
  const { t } = useTranslation('warehouses');
  const [form] = Form.useForm();
  const [problem, setProblem] = useState<string | null>(null);
  const actions = useWarehouseActions();
  const custom = useCustomFields('WAREHOUSE');
  const pending = actions.create.isPending || actions.update.isPending;

  const submit = async (values: Record<string, unknown>) => {
    setProblem(null);
    const body: WarehouseInput = {
      name_en: String(values.name_en ?? '').trim(),
      name_bn: String(values.name_bn ?? '').trim(),
      warehouse_type: values.warehouse_type as WarehouseInput['warehouse_type'],
      org_unit: (values.org_unit as string | null | undefined) ?? null,
      address: String(values.address ?? ''),
      latitude: values.latitude ? String(values.latitude) : null,
      longitude: values.longitude ? String(values.longitude) : null,
      custom_fields: customFieldBody(
        values.custom_fields as Record<string, unknown>,
        custom.fields,
      ),
    };
    try {
      const saved = editing
        ? await actions.update.mutateAsync({
            id: editing.id,
            ...body,
            status: values.status as WarehouseInput['status'],
          })
        : await actions.create.mutateAsync({ ...body, code: String(values.code ?? '').trim() });
      onSaved?.(saved);
      onClose();
    } catch (error) {
      setProblem(applyServerErrors(form, error));
    }
  };

  return (
    <Modal
      open
      title={editing ? t('form.editTitle', { code: editing.code }) : t('form.newTitle')}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={t('save', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={pending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={(v) => void submit(v)}
        initialValues={{
          code: editing?.code,
          name_en: editing?.name_en,
          name_bn: editing?.name_bn,
          warehouse_type: editing?.warehouse_type ?? 'CENTRAL',
          org_unit: editing?.org_unit ?? null,
          address: editing?.address,
          latitude: editing?.latitude ?? undefined,
          longitude: editing?.longitude ?? undefined,
          status: editing?.status ?? 'ACTIVE',
          custom_fields: editing?.custom_fields ?? {},
        }}
      >
        <Form.Item
          name="code"
          label={t('form.code')}
          rules={editing ? [] : [required(t)]}
          extra={editing ? t('form.codeFixed') : t('form.codeHint')}
        >
          <Input maxLength={40} disabled={Boolean(editing)} className="mono" />
        </Form.Item>
        <Form.Item name="name_en" label={t('form.nameEn')} rules={[required(t)]}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="name_bn" label={t('form.nameBn')}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="warehouse_type" label={t('form.type')}>
          <Select options={WAREHOUSE_TYPES.map((v) => ({ value: v, label: t(`types.${v}`) }))} />
        </Form.Item>
        <Form.Item name="org_unit" label={t('form.unit')} extra={t('form.unitHint')}>
          <UnitSelect />
        </Form.Item>
        {editing && (
          <Form.Item name="status" label={t('form.status')}>
            <Select
              options={OPERATIONAL_STATUSES.map((v) => ({ value: v, label: t(`status.${v}`) }))}
            />
          </Form.Item>
        )}
        <Form.Item name="address" label={t('form.address')}>
          <Input.TextArea rows={2} maxLength={2000} />
        </Form.Item>
        <div className="form-grid">
          <Form.Item name="latitude" label={t('form.latitude')}>
            <Input inputMode="decimal" />
          </Form.Item>
          <Form.Item name="longitude" label={t('form.longitude')}>
            <Input inputMode="decimal" />
          </Form.Item>
        </div>
        <CustomFieldInputs fields={custom.fields} />
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}
