import { Form, Input, Select, Switch } from 'antd';
import { forwardRef } from 'react';
import { useTranslation } from 'react-i18next';
import { localLabel } from '@/api/masterdata';
import type { CustomField } from '@/api/masterdata';
import { ItemPicker } from '@/components/ItemPicker';
import { required } from '@/components/formHelpers';
import { BrandSelect, CategoryTreeSelect, ManufacturerSelect } from './selects';

interface ControlProps {
  field: CustomField;
  // injected by Form.Item (`id` ties the label to the input)
  id?: string;
  value?: unknown;
  checked?: boolean;
  onChange?: (value: unknown) => void;
}

function FieldInput({ field, id, value, checked, onChange }: ControlProps) {
  const { i18n } = useTranslation();
  const options = field.choices.map((c) => ({
    value: c.value,
    label: localLabel(c, i18n.language),
  }));
  const text = typeof value === 'string' || typeof value === 'number' ? value : '';
  switch (field.data_type) {
    case 'NUMBER':
      return (
        <Input
          id={id}
          inputMode="decimal"
          value={text}
          onChange={(e) => onChange?.(e.target.value)}
        />
      );
    case 'DATE':
      return (
        <Input id={id} type="date" value={text} onChange={(e) => onChange?.(e.target.value)} />
      );
    case 'BOOL':
      return <Switch id={id} checked={Boolean(checked)} onChange={(v) => onChange?.(v)} />;
    case 'CHOICE':
      return (
        <Select
          id={id}
          allowClear
          options={options}
          value={value as string | undefined}
          onChange={onChange}
        />
      );
    case 'MULTI':
      return (
        <Select
          id={id}
          mode="multiple"
          allowClear
          options={options}
          value={value as string[] | undefined}
          onChange={onChange}
        />
      );
    case 'REF': {
      const pick = { id, value: value as string | null | undefined, onChange };
      if (field.ref_entity === 'ITEM') return <ItemPicker {...pick} />;
      if (field.ref_entity === 'CATEGORY') return <CategoryTreeSelect {...pick} />;
      if (field.ref_entity === 'BRAND') return <BrandSelect {...pick} />;
      return <ManufacturerSelect {...pick} />;
    }
    default:
      return (
        <Input id={id} maxLength={2000} value={text} onChange={(e) => onChange?.(e.target.value)} />
      );
  }
}

/** The input for one definition. Form.Item hands it `value` and `onChange` (`checked` for yes/no). The wrapper gives
 * the form an element to hold on to, so a server error finds the field by its name. */
const Control = forwardRef<HTMLDivElement, ControlProps>(function Control(props, ref) {
  return (
    <div ref={ref} className="custom-field-control">
      <FieldInput {...props} />
    </div>
  );
});

/** One form field for every custom field that applies to the record being edited, built from the definitions.
 * The values live under `custom_fields.<code>`; the server's errors for a field land on that field. */
export function CustomFieldInputs({ fields }: { fields: CustomField[] }) {
  const { t, i18n } = useTranslation('masterdata');
  return (
    <>
      {fields.map((field) => (
        <Form.Item
          key={field.id}
          name={['custom_fields', field.code]}
          label={localLabel(field, i18n.language)}
          valuePropName={field.data_type === 'BOOL' ? 'checked' : 'value'}
          rules={field.is_required && field.data_type !== 'BOOL' ? [required(t)] : undefined}
          extra={field.is_unique ? t('customFields.uniqueHint') : undefined}
        >
          <Control field={field} />
        </Form.Item>
      ))}
    </>
  );
}

/** The `custom_fields` of a form submit: only the fields that apply, empty ones as null (clears the value). */
export function customFieldBody(
  values: Record<string, unknown> | undefined,
  fields: CustomField[],
): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const field of fields) {
    const raw = values?.[field.code];
    if (raw === undefined) continue; // never touched: leave the stored value alone
    out[field.code] = raw === '' || (Array.isArray(raw) && raw.length === 0) ? null : raw;
  }
  return out;
}
