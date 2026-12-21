import { TreeSelect } from 'antd';
import type { TreeSelectProps } from 'antd';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { useLocationTree } from '@/api/warehouses';
import type { LocationNode } from '@/api/warehouses';

interface Props {
  warehouse: string | undefined;
  value?: string | null;
  onChange?: (value: string | null) => void;
  id?: string;
  allowClear?: boolean;
  disabled?: boolean;
  placeholder?: string;
  /** Leave out the system locations (receiving, quarantine, in transit, ...). Default: true. */
  withoutSystem?: boolean;
  /** Locations that cannot be chosen, with everything below them (e.g. the place being moved). */
  exclude?: string[];
}

type Node = NonNullable<TreeSelectProps['treeData']>[number];

function convert(node: LocationNode, exclude: string[], withoutSystem: boolean): Node | null {
  if (exclude.includes(node.id) || (withoutSystem && node.system_type)) return null;
  return {
    key: node.id,
    value: node.id,
    title: node.full_code,
    disabled: !node.is_active,
    children: node.children
      .map((c) => convert(c, exclude, withoutSystem))
      .filter((c): c is Node => c !== null),
  };
}

/** A tree dropdown over the locations of one warehouse. Works as an antd Form field: the value is the location id. */
export function LocationTreeSelect({
  warehouse,
  value,
  onChange,
  id,
  allowClear = true,
  disabled,
  placeholder,
  withoutSystem = true,
  exclude = [],
}: Props) {
  const { t } = useTranslation();
  const tree = useLocationTree(warehouse, false);
  const key = exclude.join(',');
  const data = useMemo(
    () =>
      (tree.data ?? [])
        .map((n) => convert(n, key ? key.split(',') : [], withoutSystem))
        .filter((n): n is Node => n !== null),
    [tree.data, key, withoutSystem],
  );
  return (
    <TreeSelect
      id={id}
      showSearch
      allowClear={allowClear}
      disabled={disabled || !warehouse}
      loading={tree.isLoading}
      status={tree.isError ? 'error' : undefined}
      value={value ?? undefined}
      onChange={(v: string | undefined) => onChange?.(v ?? null)}
      placeholder={placeholder ?? t('locationTreeSelect.placeholder')}
      treeData={data}
      treeDefaultExpandAll
      treeNodeFilterProp="title"
      notFoundContent={tree.isError ? t('locationTreeSelect.error') : t('locationTreeSelect.none')}
    />
  );
}
