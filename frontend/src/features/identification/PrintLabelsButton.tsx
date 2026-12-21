import { Alert, Button, Form, InputNumber, Modal, Select } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useLabelTemplates, usePrintLabels } from '@/api/labels';
import type { LabelTarget } from '@/api/labels';
import { localName } from '@/api/masterdata';
import { useCan } from '@/auth/useCan';

/** "Print labels" for whatever the screen has picked: choose a template, get a file. */
export function PrintLabelsButton({
  targets,
  size,
  showCount = false,
}: {
  targets: LabelTarget[];
  size?: 'small';
  showCount?: boolean;
}) {
  const { t } = useTranslation('identification');
  const can = useCan();
  const [open, setOpen] = useState(false);
  if (!can('identification.label.print')) return null;
  return (
    <>
      <Button size={size} disabled={targets.length === 0} onClick={() => setOpen(true)}>
        {showCount ? t('printCount', { n: targets.length }) : t('print')}
      </Button>
      {open && <PrintDialog targets={targets} onClose={() => setOpen(false)} />}
    </>
  );
}

function PrintDialog({ targets, onClose }: { targets: LabelTarget[]; onClose: () => void }) {
  const { t, i18n } = useTranslation('identification');
  const templates = useLabelTemplates();
  const print = usePrintLabels();
  const [chosen, setChosen] = useState<string>();
  const [format, setFormat] = useState<'PDF' | 'ZPL'>('PDF');
  const [copies, setCopies] = useState(1);
  const active = (templates.data?.results ?? []).filter((x) => x.is_active);
  const template = chosen ?? active[0]?.id;
  const problem = print.error
    ? ((print.error as { localized?: () => string }).localized?.() ?? t('printFailed'))
    : templates.isError
      ? t('templatesError')
      : null;

  return (
    <Modal
      open
      title={t('printCount', { n: targets.length })}
      onCancel={onClose}
      okText={t('download')}
      cancelText={t('cancel', { ns: 'common' })}
      confirmLoading={print.isPending}
      okButtonProps={{ disabled: !template }}
      onOk={() =>
        template &&
        print.mutate({ template, format, copies, targets }, { onSuccess: () => onClose() })
      }
    >
      <Form layout="vertical">
        <Form.Item label={t('template')} htmlFor="label-template">
          <Select
            id="label-template"
            loading={templates.isLoading}
            value={template}
            onChange={setChosen}
            options={active.map((x) => ({ value: x.id, label: localName(x, i18n.language) }))}
          />
        </Form.Item>
        <Form.Item
          label={t('format')}
          htmlFor="label-format"
          extra={format === 'ZPL' && t('zplHint')}
        >
          <Select
            id="label-format"
            value={format}
            onChange={setFormat}
            options={[
              { value: 'PDF', label: 'PDF' },
              { value: 'ZPL', label: 'ZPL' },
            ]}
          />
        </Form.Item>
        <Form.Item label={t('copies')} htmlFor="label-copies">
          <InputNumber
            id="label-copies"
            min={1}
            max={100}
            precision={0}
            value={copies}
            onChange={(v) => setCopies(v ?? 1)}
          />
        </Form.Item>
      </Form>
      {problem && <Alert type="error" showIcon title={problem} />}
    </Modal>
  );
}
