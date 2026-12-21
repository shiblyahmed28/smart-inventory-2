import { Input, type InputProps } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { formatFtIn, isFtIn, parseFtIn } from '@/i18n/lengths';

const DECIMAL = /^\d{0,12}(\.\d{0,6})?$/;
const LENGTH = /^[\d০-৯.\-'"′″ ]{0,30}$/;

type Props = Omit<InputProps, 'value' | 'onChange'> & {
  /** A decimal string; for a feet-inches unit, decimal feet. */
  value?: string;
  onChange?: (value: string) => void;
  uom?: string;
};

/** A quantity box. For a unit shown as feet-inches it takes `712'-6"`, `712-6` or `712.5` and reports decimal
 * feet ('' while what is typed is not a length). */
export function QtyField({ value = '', onChange, uom, onBlur, status, ...rest }: Props) {
  const { t } = useTranslation();
  const feet = isFtIn(uom);
  const [typed, setTyped] = useState<{ text: string; value: string } | null>(null);
  const [left, setLeft] = useState(false);
  // what was typed stays while it still stands for the value; otherwise the value was set from outside
  const text = !feet
    ? value
    : typed && typed.value === value
      ? typed.text
      : /^\d+(\.\d*)?$/.test(value)
        ? formatFtIn(value)
        : value;
  const bad = feet && left && text !== '' && parseFtIn(text) === null;
  return (
    <Input
      {...rest}
      inputMode={feet ? 'text' : 'decimal'}
      value={text}
      status={bad ? 'error' : status}
      title={feet ? t('qtyInput.ftInHint') : rest.title}
      onBlur={(e) => {
        setLeft(true);
        onBlur?.(e);
      }}
      onChange={(e) => {
        const next = e.target.value;
        if (!feet) {
          if (DECIMAL.test(next)) onChange?.(next);
          return;
        }
        if (!LENGTH.test(next)) return;
        const parsed = parseFtIn(next);
        const reported = parsed !== null && !parsed.startsWith('-') ? parsed : '';
        setTyped({ text: next, value: reported });
        setLeft(false);
        onChange?.(reported);
      }}
    />
  );
}
