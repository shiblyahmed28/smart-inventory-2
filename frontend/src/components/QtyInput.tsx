import { Select, Space } from 'antd';
import { useTranslation } from 'react-i18next';
import { formatQty, multiplyDecimals } from '@/i18n/decimal';
import { QtyField } from '@/components/QtyField';

export interface QtyValue {
  /** As typed: a decimal string, never a number. */
  qty: string;
  uom: string;
}

export interface QtyUnit {
  id: string;
  code: string;
  /** How many base units one of these is, as a decimal string; "1" for the base unit itself. */
  factor: string;
}

interface Props {
  value?: QtyValue;
  onChange?: (value: QtyValue) => void;
  units: QtyUnit[];
  baseCode: string;
  id?: string;
  disabled?: boolean;
}

/** A quantity with its unit, and what that is in the item's base unit. Works as an antd Form field. */
export function QtyInput({ value, onChange, units, baseCode, id, disabled }: Props) {
  const { t, i18n } = useTranslation();
  const current = value ?? { qty: '', uom: units[0]?.id ?? '' };
  const unit = units.find((u) => u.id === current.uom);
  const base =
    unit && unit.factor !== '1' && current.qty ? multiplyDecimals(current.qty, unit.factor) : null;
  return (
    <div>
      <Space.Compact style={{ width: '100%' }}>
        <QtyField
          uom={unit?.code}
          id={id}
          disabled={disabled}
          value={current.qty}
          aria-label={t('qtyInput.qty')}
          onChange={(qty) => onChange?.({ ...current, qty })}
        />
        <Select
          disabled={disabled}
          aria-label={t('qtyInput.uom')}
          value={current.uom || undefined}
          style={{ minWidth: 110 }}
          onChange={(uom) => onChange?.({ ...current, uom })}
          options={units.map((u) => ({ value: u.id, label: u.code }))}
        />
      </Space.Compact>
      {base !== null && (
        <div className="muted">
          {t('qtyInput.base', { qty: formatQty(base, i18n.language, baseCode), uom: baseCode })}
        </div>
      )}
    </div>
  );
}
