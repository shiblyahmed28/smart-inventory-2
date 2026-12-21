import {
  Alert,
  Button,
  Checkbox,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  TreeSelect,
} from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { DOCUMENT_TYPES, useChainActions, useResolvers } from '@/api/approvals';
import type { Chain, ChainBody, ChainStep, Conditions, StepMode } from '@/api/approvals';
import { useIdempotencyKey } from '@/api/idempotency';
import { applyServerErrors, required } from '@/components/formHelpers';
import { WarehousePicker } from '@/components/WarehousePicker';
import { localizeDigits } from '@/i18n/digits';
import { useChoices } from './common';

const MODES: StepMode[] = ['ANY_ONE', 'ALL_REQUIRED', 'MIN_N_OF_M'];
const NEW_STEP: ChainStep = {
  mode: 'ANY_ONE',
  min_approvals: 1,
  org_unit_head: false,
  permission_holders: false,
  roles: [],
  users: [],
  resolver: '',
  optional: false,
};

type ChainForm = Omit<ChainBody, 'conditions'> & Conditions;

const amount = (v: unknown) => (v == null || v === '' ? null : String(v));

/** Conditions left empty are not conditions. */
function body(values: ChainForm): ChainBody {
  const { min_value, warehouse_ids, category_ids, org_unit_ids, ...rest } = values;
  const conditions: Conditions = {
    ...(min_value != null && String(min_value) !== '' && { min_value: String(min_value) }),
    ...(warehouse_ids?.length && { warehouse_ids }),
    ...(category_ids?.length && { category_ids }),
    ...(org_unit_ids?.length && { org_unit_ids }),
  };
  return {
    ...rest,
    name_bn: rest.name_bn ?? '',
    conditions,
    steps: rest.steps.map(({ order: _order, ...step }, index) => ({
      ...step,
      resolver: step.resolver ?? '',
      optional: index === 0 && Boolean(step.optional),
      min_amount: amount(step.min_amount),
      min_qty_factor: amount(step.min_qty_factor),
      min_approvals: step.min_approvals ?? 1,
      roles: step.roles ?? [],
      users: step.users ?? [],
    })),
  };
}

export function ChainModal({ chain, onClose }: { chain: Chain | null; onClose: () => void }) {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const choices = useChoices(lang);
  const actions = useChainActions();
  const resolvers = useResolvers().data ?? [];
  const idempotency = useIdempotencyKey();
  const [form] = Form.useForm<ChainForm>();
  const [problem, setProblem] = useState<string | null>(null);
  const steps = Form.useWatch('steps', form);

  const submit = async () => {
    const values = await form.validateFields().catch(() => null);
    if (!values) return;
    setProblem(null);
    try {
      if (chain) {
        await actions.update.mutateAsync({
          id: chain.id,
          version: chain.version,
          body: body(values),
          key: idempotency.key(),
        });
      } else await actions.create.mutateAsync({ body: body(values), key: idempotency.key() });
      onClose();
    } catch (error) {
      idempotency.renew();
      setProblem(applyServerErrors(form, error));
    }
  };

  const many = {
    mode: 'multiple' as const,
    allowClear: true,
    optionFilterProp: 'label',
    loading: choices.loading,
  };
  const tree = {
    multiple: true,
    allowClear: true,
    treeDefaultExpandAll: true,
    treeNodeFilterProp: 'title',
  };

  return (
    <Modal
      open
      width={720}
      title={chain ? t('chains.editTitle') : t('chains.add')}
      okText={t('save', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={actions.create.isPending || actions.update.isPending}
      onOk={() => void submit()}
      onCancel={onClose}
    >
      {problem && <Alert type="error" showIcon title={problem} style={{ marginBottom: 12 }} />}
      {choices.failed && (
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
          chain
            ? { ...chain, ...chain.conditions }
            : { document_type: 'adjustment', priority: 100, steps: [NEW_STEP] }
        }
      >
        <Form.Item name="document_type" label={t('chains.type')}>
          <Select
            disabled={chain !== null}
            options={DOCUMENT_TYPES.map((code) => ({ value: code, label: t(`types.${code}`) }))}
          />
        </Form.Item>
        <Form.Item name="name_en" label={t('chains.nameEn')} rules={[required(t)]}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="name_bn" label={t('chains.nameBn')}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="priority" label={t('chains.priority')} extra={t('chains.priorityHint')}>
          <InputNumber min={0} max={100000} precision={0} />
        </Form.Item>

        <h4>{t('chains.conditions')}</h4>
        <div className="muted">{t('chains.conditionsHint')}</div>
        <Form.Item name="min_value" label={t('conditions.min_value')}>
          <InputNumber min="0" stringMode style={{ width: 200 }} />
        </Form.Item>
        <Form.Item name="warehouse_ids" label={t('conditions.warehouse_ids')}>
          <WarehousePicker multiple />
        </Form.Item>
        <Form.Item name="category_ids" label={t('conditions.category_ids')}>
          <TreeSelect {...tree} treeData={choices.categories} />
        </Form.Item>
        <Form.Item name="org_unit_ids" label={t('conditions.org_unit_ids')}>
          <TreeSelect {...tree} treeData={choices.units} />
        </Form.Item>

        <h4>{t('chains.steps')}</h4>
        <Form.List name="steps">
          {(fields, { add, remove, move }) => (
            <div className="stack">
              {fields.map(({ key, name }, index) => (
                <fieldset key={key} className="card">
                  <legend>{t('step', { number: localizeDigits(index + 1, lang) })}</legend>
                  <Form.Item name={[name, 'mode']} label={t('chains.mode')}>
                    <Select options={MODES.map((m) => ({ value: m, label: t(`modeName.${m}`) }))} />
                  </Form.Item>
                  {steps?.[name]?.mode === 'MIN_N_OF_M' && (
                    <Form.Item name={[name, 'min_approvals']} label={t('chains.howMany')}>
                      <InputNumber min={1} max={50} precision={0} />
                    </Form.Item>
                  )}
                  <Form.Item name={[name, 'users']} label={t('chains.users')}>
                    <Select {...many} options={choices.users} />
                  </Form.Item>
                  <Form.Item name={[name, 'roles']} label={t('chains.roles')}>
                    <Select {...many} options={choices.roles} />
                  </Form.Item>
                  {(resolvers.length > 0 || Boolean(steps?.[name]?.resolver)) && (
                    <Form.Item name={[name, 'resolver']} label={t('chains.resolver')}>
                      <Select
                        options={[
                          { value: '', label: t('chains.noResolver') },
                          ...resolvers.map((r) => ({
                            value: r.code,
                            label: (lang === 'bn' && r.name_bn) || r.name_en,
                          })),
                        ]}
                      />
                    </Form.Item>
                  )}
                  <Space wrap align="start">
                    <Form.Item name={[name, 'min_amount']} label={t('chains.minAmount')}>
                      <InputNumber min="0" stringMode style={{ width: 200 }} />
                    </Form.Item>
                    <Form.Item name={[name, 'min_qty_factor']} label={t('chains.minQtyFactor')}>
                      <InputNumber min="0" stringMode style={{ width: 200 }} />
                    </Form.Item>
                  </Space>
                  <div className="muted">{t('chains.thresholdHint')}</div>
                  {index === 0 && (
                    <Form.Item
                      name={[name, 'optional']}
                      valuePropName="checked"
                      extra={t('chains.optionalHint')}
                    >
                      <Checkbox>{t('chains.optional')}</Checkbox>
                    </Form.Item>
                  )}
                  <Form.Item name={[name, 'org_unit_head']} valuePropName="checked" noStyle>
                    <Checkbox>{t('chains.head')}</Checkbox>
                  </Form.Item>
                  <Form.Item name={[name, 'permission_holders']} valuePropName="checked" noStyle>
                    <Checkbox>{t('chains.holders')}</Checkbox>
                  </Form.Item>
                  <Space wrap style={{ marginTop: 8 }}>
                    <Button
                      size="small"
                      disabled={index === 0}
                      onClick={() => move(index, index - 1)}
                    >
                      {t('chains.up')}
                    </Button>
                    <Button
                      size="small"
                      disabled={index === fields.length - 1}
                      onClick={() => move(index, index + 1)}
                    >
                      {t('chains.down')}
                    </Button>
                    <Button
                      size="small"
                      danger
                      disabled={fields.length === 1}
                      onClick={() => remove(name)}
                    >
                      {t('chains.removeStep')}
                    </Button>
                  </Space>
                </fieldset>
              ))}
              <Button disabled={fields.length >= 10} onClick={() => add(NEW_STEP)}>
                {t('chains.addStep')}
              </Button>
            </div>
          )}
        </Form.List>
      </Form>
    </Modal>
  );
}
