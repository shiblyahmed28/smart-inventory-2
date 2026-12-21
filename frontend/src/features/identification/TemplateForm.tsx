import { Alert, Checkbox, Form, Input, InputNumber, Modal, Select, Switch } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { LABEL_FIELDS, usePreview, useSaveTemplate } from '@/api/labels';
import type { LabelTemplate, LabelTemplateBody } from '@/api/labels';
import { applyServerErrors, required } from '@/components/formHelpers';
import { useDebounced } from '@/components/useDebounced';

const NEW: LabelTemplateBody = {
  code: '',
  name_en: '',
  name_bn: '',
  layout: 'SINGLE',
  width_mm: '50',
  height_mm: '25',
  columns: 1,
  rows: 1,
  symbology: 'CODE128',
  language: 'both',
  fields: ['name', 'value'],
  is_active: true,
};

/** The template editor, with the server's own rendering of one page beside the form. */
export function TemplateForm({
  template,
  onClose,
}: {
  template?: LabelTemplate;
  onClose: () => void;
}) {
  const { t } = useTranslation('identification');
  const [form] = Form.useForm<LabelTemplateBody>();
  const save = useSaveTemplate();
  const [problem, setProblem] = useState<string | null>(null);
  const initial: LabelTemplateBody = template ?? NEW;
  const typed = Form.useWatch([], form);
  const settled = useDebounced(JSON.stringify({ ...initial, ...typed }), 400);
  const preview = usePreview(JSON.parse(settled) as LabelTemplateBody);
  const sheet = (typed?.layout ?? initial.layout) === 'SHEET';

  const choices = (group: string, values: string[]) =>
    values.map((v) => ({ value: v, label: t(`${group}.${v}`) }));

  const submit = async (values: LabelTemplateBody) => {
    setProblem(null);
    try {
      await save.mutateAsync({
        template,
        body: { ...values, width_mm: String(values.width_mm), height_mm: String(values.height_mm) },
      });
      onClose();
    } catch (error) {
      setProblem(applyServerErrors(form, error));
    }
  };

  return (
    <Modal
      open
      width={900}
      title={template ? t('editTemplate', { code: template.code }) : t('newTemplate')}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={t('save', { ns: 'common' })}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={save.isPending}
    >
      <div className="split">
        <Form
          form={form}
          layout="vertical"
          initialValues={initial}
          onFinish={(v) => void submit(v)}
        >
          <div className="form-grid">
            <Form.Item name="code" label={t('code')} rules={[required(t)]}>
              <Input maxLength={30} className="mono" />
            </Form.Item>
            <Form.Item name="name_en" label={t('nameEn')} rules={[required(t)]}>
              <Input maxLength={100} />
            </Form.Item>
            <Form.Item name="name_bn" label={t('nameBn')}>
              <Input maxLength={100} />
            </Form.Item>
            <Form.Item name="layout" label={t('layout')}>
              <Select options={choices('layouts', ['SINGLE', 'SHEET'])} />
            </Form.Item>
            <Form.Item name="width_mm" label={t('width')} rules={[required(t)]}>
              <InputNumber min="20" max="210" stringMode />
            </Form.Item>
            <Form.Item name="height_mm" label={t('height')} rules={[required(t)]}>
              <InputNumber min="15" max="297" stringMode />
            </Form.Item>
            {sheet && (
              <>
                <Form.Item name="columns" label={t('columns')}>
                  <InputNumber min={1} max={8} precision={0} />
                </Form.Item>
                <Form.Item name="rows" label={t('rows')}>
                  <InputNumber min={1} max={20} precision={0} />
                </Form.Item>
              </>
            )}
            <Form.Item name="symbology" label={t('symbology')}>
              <Select options={choices('symbologies', ['CODE128', 'QR', 'BOTH'])} />
            </Form.Item>
            <Form.Item name="language" label={t('language')}>
              <Select options={choices('languages', ['en', 'bn', 'both'])} />
            </Form.Item>
          </div>
          <Form.Item name="fields" label={t('fields')}>
            <Checkbox.Group
              options={LABEL_FIELDS.map((v) => ({ value: v, label: t(`fieldNames.${v}`) }))}
            />
          </Form.Item>
          <Form.Item name="is_active" label={t('inUse')} valuePropName="checked">
            <Switch />
          </Form.Item>
          {problem && <Alert type="error" showIcon title={problem} />}
        </Form>
        <div>
          <h3>{t('preview')}</h3>
          {preview.isError ? (
            <Alert type="info" showIcon title={t('previewError')} />
          ) : (
            <iframe
              className="label-preview"
              title={t('preview')}
              sandbox=""
              srcDoc={preview.data?.html ?? ''}
            />
          )}
        </div>
      </div>
    </Modal>
  );
}
