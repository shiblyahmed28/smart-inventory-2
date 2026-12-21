import { useCategoryTree, localName } from '@/api/masterdata';
import type { CategoryNode } from '@/api/masterdata';
import { useOrgUnitTree } from '@/api/organizations';
import type { OrgUnitNode } from '@/api/organizations';
import { useAllRows } from '@/api/paged';
import type { UserRow } from '@/api/accounts';
import type { Role } from '@/api/rbac';

export interface TreeOption {
  value: string;
  title: string;
  children: TreeOption[];
}

const tree = <T extends CategoryNode | OrgUnitNode>(nodes: T[], language: string): TreeOption[] =>
  nodes.map((n) => ({
    value: n.id,
    title: localName(n, language),
    children: tree((n.children ?? []) as T[], language),
  }));

/** The names the chain designer chooses from. */
export function useChoices(language: string) {
  const roles = useAllRows<Role>('roles', '/api/v1/roles/');
  const users = useAllRows<UserRow>('users', '/api/v1/users/');
  const categories = useCategoryTree(false);
  const units = useOrgUnitTree(false);
  return {
    roles: (roles.data?.results ?? []).map((r) => ({
      value: r.id,
      label: (language === 'bn' && r.name_bn) || r.name_en,
    })),
    users: (users.data?.results ?? []).map((u) => ({ value: u.id, label: u.display_name })),
    categories: tree(categories.data ?? [], language),
    units: tree(units.data ?? [], language),
    loading: roles.isLoading || users.isLoading,
    failed: roles.isError || users.isError,
  };
}
