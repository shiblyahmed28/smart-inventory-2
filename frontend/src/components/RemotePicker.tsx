import { Select } from 'antd';
import type { ReactNode } from 'react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useRecord } from '@/api/masterdata';
import { usePagedList } from '@/api/paged';
import type { ListParams } from '@/api/paged';
import { useDebounced } from './useDebounced';

export interface PickerProps {
  value?: string | null;
  onChange?: (value: string | null) => void;
  id?: string;
  allowClear?: boolean;
  disabled?: boolean;
  placeholder?: string;
  /** Extra list filters, e.g. `{ party_type: 'CUSTOMER' }`. Inactive rows are always left out. */
  params?: ListParams;
}

/** A search-as-you-type picker over `/api/v1/<resource>/?search=`. Works as an antd Form field: the value is the id.
 * The chosen record is looked up by id when it is not in the current results, so its label always shows. */
export function RemotePicker<T extends { id: string }>({
  resource,
  label,
  value,
  onChange,
  id,
  allowClear = true,
  disabled,
  placeholder,
  params,
  emptyKey,
}: PickerProps & {
  resource: string;
  label: (row: T, language: string) => ReactNode;
  emptyKey: string;
}) {
  const { t, i18n } = useTranslation();
  const [term, setTerm] = useState('');
  const search = useDebounced(term.trim());
  const list = usePagedList<T>(resource, `/api/v1/${resource}/`, {
    search,
    page_size: 20,
    is_active: 'true',
    ...params,
  });
  const rows = list.data?.results ?? [];
  const chosen = useRecord<T>(resource, value && !rows.some((r) => r.id === value) ? value : null);
  const picked = chosen.data;
  const shown = picked ? [picked, ...rows.filter((r) => r.id !== picked.id)] : rows;

  return (
    <Select
      id={id}
      showSearch
      allowClear={allowClear}
      disabled={disabled}
      filterOption={false}
      value={value ?? undefined}
      onChange={(v) => onChange?.(v ?? null)}
      onSearch={setTerm}
      onOpenChange={(open) => !open && setTerm('')}
      loading={list.isFetching}
      placeholder={placeholder ?? t(`${emptyKey}.placeholder`)}
      notFoundContent={
        list.isError ? t('picker.error') : list.isFetching ? t('loading') : t('picker.none')
      }
      options={shown.map((row) => ({ value: row.id, label: label(row, i18n.language) }))}
    />
  );
}
