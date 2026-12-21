import { Input, Select } from 'antd';
import { useTranslation } from 'react-i18next';
import { STATUS_CODES, TXN_TYPES } from '@/api/inventory';

interface Props {
  value: string | undefined;
  onChange: (value: string | undefined) => void;
}

export function StatusFilter({ value, onChange }: Props) {
  const { t } = useTranslation('inventory');
  return (
    <Select
      allowClear
      placeholder={t('columns.status')}
      aria-label={t('columns.status')}
      value={value}
      onChange={onChange}
      style={{ minWidth: 150 }}
      options={STATUS_CODES.map((v) => ({ value: v, label: t(`statuses.${v}`) }))}
    />
  );
}

export function TypeFilter({ value, onChange }: Props) {
  const { t } = useTranslation('inventory');
  return (
    <Select
      allowClear
      placeholder={t('columns.type')}
      aria-label={t('columns.type')}
      value={value}
      onChange={onChange}
      style={{ minWidth: 180 }}
      options={TXN_TYPES.map((v) => ({ value: v, label: t(`txnTypes.${v}`) }))}
    />
  );
}

export function DateFilter({ value, onChange, label }: Props & { label: string }) {
  return (
    <label className="date-filter">
      <span className="muted">{label}</span>
      <Input
        type="date"
        value={value ?? ''}
        onChange={(e) => onChange(e.target.value || undefined)}
      />
    </label>
  );
}
