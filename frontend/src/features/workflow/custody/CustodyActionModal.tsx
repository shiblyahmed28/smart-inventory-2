import { Alert, Form, Input, Modal } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useCustodyAction } from '@/api/custody';
import type { CustodyRow } from '@/api/custody';
import { useIdempotencyKey } from '@/api/idempotency';
import { applyServerErrors, required } from '@/components/formHelpers';
import { RemotePicker } from '@/components/RemotePicker';
import { itemName } from './columns';
import { QtyField } from '@/components/QtyField';

export type CustodyStep = 'transfer' | 'write-off';

/** Hand a thing on to another employee, or ask for a lost one to be written off. */
export function CustodyActionModal({
  row,
  step,
  onClose,
  onDone,
}: {
  row: CustodyRow;
  step: CustodyStep;
  onClose: () => void;
  onDone: (step: CustodyStep) => void;
}) {
  const { t, i18n } = useTranslation('workflow');
  const [form] = Form.useForm();
  const action = useCustodyAction();
  const idempotency = useIdempotencyKey();
  const [problem, setProblem] = useState<string | null>(null);
  const whole = row.outstanding.replace(/\.?0+$/, '');

  return (
    <Modal
      open
      title={t(`custody.titles.${step}`, { item: itemName(row, i18n.language) })}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={t(`custody.actions.${step}`)}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={action.isPending}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ qty: whole }}
        onValuesChange={() => idempotency.renew()}
        onFinish={async (values) => {
          setProblem(null);
          const body =
            step === 'transfer'
              ? { step, body: { employee: values.employee, qty: String(values.qty) } }
              : { step, body: { reason: values.reason, qty: String(values.qty) } };
          try {
            await action.mutateAsync({ id: row.id, key: idempotency.key(), ...body } as never);
            onDone(step);
          } catch (error) {
            idempotency.renew();
            setProblem(applyServerErrors(form, error));
          }
        }}
      >
        {step === 'transfer' && (
          <Form.Item name="employee" label={t('custody.newHolder')} rules={[required(t)]}>
            <RemotePicker<{ id: string; employee_no: string; name_en: string; name_bn: string }>
              resource="employees"
              emptyKey="employeePicker"
              label={(e, language) =>
                `${e.employee_no} · ${(language === 'bn' && e.name_bn) || e.name_en}`
              }
            />
          </Form.Item>
        )}
        <Form.Item
          name="qty"
          label={t('custody.qty', { unit: row.unit_code })}
          rules={[required(t)]}
        >
          <QtyField uom={row.unit_code} disabled={Boolean(row.oid)} />
        </Form.Item>
        {step === 'write-off' && (
          <>
            <Form.Item name="reason" label={t('custody.reason')} rules={[required(t)]}>
              <Input.TextArea maxLength={500} rows={3} />
            </Form.Item>
            <Alert type="info" showIcon title={t('custody.writeOffNote')} />
          </>
        )}
        {problem && <Alert type="error" showIcon title={problem} />}
      </Form>
    </Modal>
  );
}
