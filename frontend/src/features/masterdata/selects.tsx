import { Select, TreeSelect } from 'antd';
import type { DefaultOptionType } from 'antd/es/select';
import type { DataNode } from 'antd/es/tree';
import { useTranslation } from 'react-i18next';
import { localName, useAllRows, useCategoryTree } from '@/api/masterdata';
import type { CategoryNode, Master } from '@/api/masterdata';

interface FieldProps<V = string | null> {
  value?: V;
  onChange?: (value: V) => void;
  id?: string;
  allowClear?: boolean;
  disabled?: boolean;
  placeholder?: string;
}

/** A dropdown over a small master list (units, item types, brands, manufacturers, categories). Active rows only,
 * plus the row already chosen even if it was deactivated since. */
export function MasterSelect({
  resource,
  value,
  onChange,
  id,
  allowClear = true,
  disabled,
  placeholder,
  showCode = true,
}: FieldProps & { resource: string; showCode?: boolean }) {
  const { t, i18n } = useTranslation('masterdata');
  const rows = useAllRows<Master>(resource, `/api/v1/${resource}/`, { ordering: 'code' });
  const options: DefaultOptionType[] = (rows.data?.results ?? [])
    .filter((r) => r.is_active || r.id === value)
    .map((r) => ({
      value: r.id,
      label: `${showCode ? `${r.code} · ` : ''}${localName(r, i18n.language)}`,
    }));
  return (
    <Select
      id={id}
      showSearch
      allowClear={allowClear}
      disabled={disabled}
      loading={rows.isLoading}
      value={value ?? undefined}
      onChange={(v) => onChange?.(v ?? null)}
      placeholder={placeholder ?? t('choose')}
      optionFilterProp="label"
      options={options}
    />
  );
}

export const UomSelect = (props: FieldProps) => <MasterSelect resource="uoms" {...props} />;
export const ItemTypeSelect = (props: FieldProps) => (
  <MasterSelect resource="item-types" {...props} />
);
export const BrandSelect = (props: FieldProps) => <MasterSelect resource="brands" {...props} />;
export const ManufacturerSelect = (props: FieldProps) => (
  <MasterSelect resource="manufacturers" {...props} />
);

/** The category tree as a picker. */
export function CategoryTreeSelect({
  value,
  onChange,
  id,
  allowClear = true,
  disabled,
  exclude = [],
}: FieldProps & { exclude?: string[] }) {
  const { t, i18n } = useTranslation('masterdata');
  const tree = useCategoryTree(false);
  const convert = (n: CategoryNode): DataNode & { value: string } => ({
    key: n.id,
    value: n.id,
    title: `${n.code} · ${localName(n, i18n.language)}`,
    disabled: exclude.includes(n.id),
    children: n.children.filter((c) => !exclude.includes(c.id)).map(convert),
  });
  return (
    <TreeSelect
      id={id}
      showSearch
      allowClear={allowClear}
      disabled={disabled}
      loading={tree.isLoading}
      value={value ?? undefined}
      onChange={(v: string | undefined) => onChange?.(v ?? null)}
      placeholder={t('choose')}
      treeDefaultExpandAll
      treeNodeFilterProp="title"
      treeData={(tree.data ?? []).map(convert)}
    />
  );
}
