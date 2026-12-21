import { TreeSelect } from 'antd';
import { useTranslation } from 'react-i18next';
import { useCategoryTree } from '@/api/masterdata';
import type { CategoryNode } from '@/api/masterdata';
import { localName } from '@/api/masterdata';

interface TreeOption {
  value: string;
  title: string;
  children: TreeOption[];
}

/** A category filter: a category stands for itself and everything below it. */
export function CategorySelect({
  value,
  onChange,
  label,
  placeholder,
  className,
}: {
  value?: string;
  onChange: (value?: string) => void;
  label: string;
  placeholder: string;
  className?: string;
}) {
  const { i18n } = useTranslation();
  const tree = useCategoryTree(false);
  const options = (nodes: CategoryNode[]): TreeOption[] =>
    nodes.map((n) => ({
      value: n.id,
      title: localName(n, i18n.language),
      children: options(n.children),
    }));
  return (
    <TreeSelect
      className={className}
      aria-label={label}
      placeholder={placeholder}
      allowClear
      treeDefaultExpandAll
      popupMatchSelectWidth={false}
      treeData={options(tree.data ?? [])}
      value={value}
      onChange={(v: string | undefined) => onChange(v)}
    />
  );
}
