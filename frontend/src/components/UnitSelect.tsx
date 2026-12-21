import { Select } from 'antd';
import { useTranslation } from 'react-i18next';
import { useOrgUnitTree } from '@/api/organizations';
import { flattenUnits, unitLabel } from '@/features/orgUnits';

/** Picker for an organization unit (indented by depth). Works as an antd Form field. */
export function UnitSelect({
  value,
  onChange,
  allowClear = true,
  exclude = [],
  id,
}: {
  value?: string | null;
  onChange?: (value: string | null) => void;
  allowClear?: boolean;
  exclude?: string[];
  id?: string;
}) {
  const { t, i18n } = useTranslation();
  const tree = useOrgUnitTree(false);
  const units = flattenUnits(tree.data).filter((u) => !exclude.includes(u.id));
  return (
    <Select
      id={id}
      showSearch
      allowClear={allowClear}
      loading={tree.isLoading}
      value={value ?? undefined}
      onChange={(v) => onChange?.(v ?? null)}
      placeholder={t('unitSelect.placeholder')}
      optionFilterProp="label"
      options={units.map((u) => ({
        value: u.id,
        label: unitLabel(u, i18n.language),
        // a visual hint of the hierarchy without extra markup
        title: `${'—'.repeat(u.depth)} ${unitLabel(u, i18n.language)}`,
      }))}
    />
  );
}
