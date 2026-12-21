import { Tag } from 'antd';
import { useTranslation } from 'react-i18next';
import type { Assignment } from '@/api/accounts';
import { useOrgUnitTree } from '@/api/organizations';
import { flattenUnits } from '@/features/orgUnits';

/** Where an assignment applies: the whole organization, an organization unit (and below), or the role's default. */
export function ScopeChip({
  assignment,
}: {
  assignment: Pick<
    Assignment,
    'scope_mode' | 'org_unit' | 'warehouses' | 'extra_warehouses' | 'excluded_warehouses'
  >;
}) {
  const { t, i18n } = useTranslation('rbac');
  const tree = useOrgUnitTree(true);
  const unit = flattenUnits(tree.data).find((u) => u.id === assignment.org_unit);
  const label =
    assignment.scope_mode === 'ORG_UNIT'
      ? `${t('scope.ORG_UNIT')}: ${unit ? (i18n.language === 'bn' && unit.name_bn) || unit.name_en : '…'}`
      : t(`scope.${assignment.scope_mode}`);
  // a WAREHOUSES assignment shows one chip per warehouse code (WH-A, WH-B, ...)
  if (assignment.scope_mode === 'WAREHOUSES' && assignment.warehouses?.length)
    return (
      <>
        {assignment.warehouses.map((w) => (
          <Tag key={w.id} className="chip">
            {w.code}
          </Tag>
        ))}
      </>
    );
  return (
    <>
      <Tag className="chip">{label}</Tag>
      {assignment.extra_warehouses?.map((w) => (
        <Tag key={w.id} className="chip">
          {t('scope.plus', { code: w.code })}
        </Tag>
      ))}
      {assignment.excluded_warehouses?.map((w) => (
        <Tag key={w.id} className="chip">
          {t('scope.except', { code: w.code })}
        </Tag>
      ))}
    </>
  );
}
