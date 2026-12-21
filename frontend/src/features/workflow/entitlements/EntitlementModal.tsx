import { Alert, Form, Input, Modal, Radio, Select, TreeSelect } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { Employee } from '@/api/accounts';
import { useEntitlementActions } from '@/api/entitlements';
import type { EntitlementBody, EntitlementRule } from '@/api/entitlements';
import { useIdempotencyKey } from '@/api/idempotency';
import { useAllRows } from '@/api/paged';
import { applyServerErrors, required } from '@/components/formHelpers';
import { ItemPicker } from '@/components/ItemPicker';
import { useChoices } from '../common';

const WHO = ['ROLE', 'DESIGNATION', 'ORG_UNIT', 'EMPLOYEE'] as const;
const PERIODS = ['MONTH', 'QUARTER', 'YEAR', 'FISCAL_YEAR'] as const;
const MODES = ['WARN', 'BLOCK', 'EXTRA_APPROVAL'] as const;

type RuleForm = EntitlementBody & { subject: 'item' | 'category' };

export function EntitlementModal({
  rule,
  onClose,
}: {
  rule: EntitlementRule | null;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const choices = useChoices(lang);
  const employees = useAllRows<Employee>('employees', '/api/v1/employees/');
  const { save } = useEntitlementActions();
  const idempotency = useIdempotencyKey();
  const [form] = Form.useForm<RuleForm>();
  const [problem, setProblem] = useState<string | null>(null);
  const who = Form.useWatch('who_type', form) ?? rule?.who_type ?? 'ROLE';
  const subject = Form.useWatch('subject', form) ?? (rule?.category ? 'category' : 'item');
  const mode = Form.useWatch('mode', form) ?? rule?.mode ?? 'WARN';

  const submit = async () => {
    const values = await form.validateFields().catch(() => null);
    if (!values) return;
    setProblem(null);
    const { subject: chosen, ...body } = values;
    try {
      await save.mutateAsync({
        id: rule?.id,
        // a rule is about an item or a category: the other is cleared
        body: {
          ...body,
          item: chosen === 'item' ? body.item : null,
          category: chosen === 'category' ? body.category : null,
          extra_role: body.mode === 'EXTRA_APPROVAL' ? body.extra_role : null,
        },
        key: idempotency.key(),
      });
      onClose();
    } catch (error) {
      idempotency.renew();
      setProblem(applyServerErrors(form, error));
    }
  };

  return (
    <Modal
      open
      title={t(rule ? 'rules.editTitle' : 'rules.add')}
      okText={t('save', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={save.isPending}
      onOk={() => void submit()}
      onCancel={onClose}
    >
      {problem && <Alert type="error" showIcon title={problem} style={{ marginBottom: 12 }} />}
      {(choices.failed || employees.isError) && (
        <Alert
          type="warning"
          showIcon
          title={t('chains.choicesFailed')}
          style={{ marginBottom: 12 }}
        />
      )}
      <Form
        form={form}
        layout="vertical"
        onValuesChange={() => idempotency.renew()}
        initialValues={
          rule
            ? { ...rule, subject: rule.category ? 'category' : 'item' }
            : { who_type: 'ROLE', subject: 'item', period: 'MONTH', mode: 'WARN' }
        }
      >
        <Form.Item name="who_type" label={t('rules.who')}>
          <Select options={WHO.map((x) => ({ value: x, label: t(`rules.whoType.${x}`) }))} />
        </Form.Item>
        {who === 'ROLE' && (
          <Form.Item name="role" label={t('rules.whoType.ROLE')} rules={[required(t)]}>
            <Select showSearch optionFilterProp="label" options={choices.roles} />
          </Form.Item>
        )}
        {who === 'DESIGNATION' && (
          <Form.Item
            name="designation"
            label={t('rules.whoType.DESIGNATION')}
            rules={[required(t)]}
          >
            <Input maxLength={150} />
          </Form.Item>
        )}
        {who === 'ORG_UNIT' && (
          <Form.Item name="org_unit" label={t('rules.whoType.ORG_UNIT')} rules={[required(t)]}>
            <TreeSelect
              treeData={choices.units}
              treeDefaultExpandAll
              treeNodeFilterProp="title"
              showSearch
            />
          </Form.Item>
        )}
        {who === 'EMPLOYEE' && (
          <Form.Item name="employee" label={t('rules.whoType.EMPLOYEE')} rules={[required(t)]}>
            <Select
              showSearch
              optionFilterProp="label"
              loading={employees.isLoading}
              options={(employees.data?.results ?? []).map((e) => ({
                value: e.id,
                label: `${e.employee_no} · ${(lang === 'bn' && e.name_bn) || e.name_en}`,
              }))}
            />
          </Form.Item>
        )}
        <Form.Item name="subject" label={t('rules.what')}>
          <Radio.Group
            options={[
              { value: 'item', label: t('rules.item') },
              { value: 'category', label: t('rules.category') },
            ]}
          />
        </Form.Item>
        {subject === 'item' ? (
          <Form.Item name="item" label={t('rules.item')} rules={[{ required: true }]}>
            <ItemPicker />
          </Form.Item>
        ) : (
          <Form.Item name="category" label={t('rules.category')} rules={[{ required: true }]}>
            <TreeSelect
              treeData={choices.categories}
              treeDefaultExpandAll
              treeNodeFilterProp="title"
              showSearch
            />
          </Form.Item>
        )}
        <Form.Item name="qty" label={t('rules.qty')} rules={[required(t)]}>
          <Input inputMode="decimal" />
        </Form.Item>
        <Form.Item name="period" label={t('rules.period')}>
          <Select options={PERIODS.map((x) => ({ value: x, label: t(`rules.periods.${x}`) }))} />
        </Form.Item>
        <Form.Item name="mode" label={t('rules.mode')}>
          <Select options={MODES.map((x) => ({ value: x, label: t(`rules.modes.${x}`) }))} />
        </Form.Item>
        {mode === 'EXTRA_APPROVAL' && (
          <Form.Item name="extra_role" label={t('rules.extraRole')} rules={[required(t)]}>
            <Select showSearch optionFilterProp="label" options={choices.roles} />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}
