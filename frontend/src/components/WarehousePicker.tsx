import { Select } from 'antd';
import { useTranslation } from 'react-i18next';
import { useAllWarehouses, warehouseName } from '@/api/warehouses';

interface Props {
  /** One id, or a list of ids when `multiple`. */
  value?: string | string[] | null;
  onChange?: (value: never) => void;
  multiple?: boolean;
  id?: string;
  allowClear?: boolean;
  disabled?: boolean;
  placeholder?: string;
  /** Leave out the warehouses that are not active (a chosen one stays visible). Default: true. */
  activeOnly?: boolean;
}

/** A dropdown over the warehouses the signed-in person reaches (the API only returns those). Works as an antd Form
 * field: the value is an id, or a list of ids with `multiple`. */
export function WarehousePicker({
  value,
  onChange,
  multiple,
  id,
  allowClear = true,
  disabled,
  placeholder,
  activeOnly = true,
}: Props) {
  const { t, i18n } = useTranslation();
  const rows = useAllWarehouses();
  const chosen = new Set(Array.isArray(value) ? value : value ? [value] : []);
  const options = (rows.data?.results ?? [])
    .filter((w) => !activeOnly || w.is_active || chosen.has(w.id))
    .map((w) => ({ value: w.id, label: warehouseName(w, i18n.language) }));
  const change = onChange as ((v: string | string[] | null) => void) | undefined;
  return (
    <Select
      id={id}
      mode={multiple ? 'multiple' : undefined}
      showSearch
      allowClear={allowClear}
      disabled={disabled}
      loading={rows.isLoading}
      status={rows.isError ? 'error' : undefined}
      value={(value ?? undefined) as string | string[] | undefined}
      onChange={(v) => change?.((v ?? (multiple ? [] : null)) as string | string[] | null)}
      placeholder={placeholder ?? t('warehousePicker.placeholder')}
      optionFilterProp="label"
      notFoundContent={rows.isError ? t('warehousePicker.error') : t('warehousePicker.none')}
      options={options}
    />
  );
}
