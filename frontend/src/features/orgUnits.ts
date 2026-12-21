import type { OrgUnitNode } from '@/api/organizations';

export interface FlatUnit {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
  depth: number;
  is_active: boolean;
}

export function flattenUnits(nodes: OrgUnitNode[] | undefined, depth = 0): FlatUnit[] {
  return (nodes ?? []).flatMap((n) => [
    {
      id: n.id,
      code: n.code,
      name_en: n.name_en,
      name_bn: n.name_bn,
      depth,
      is_active: n.is_active,
    },
    ...flattenUnits(n.children, depth + 1),
  ]);
}

export const unitLabel = (
  u: { code: string; name_en: string; name_bn: string },
  language: string,
) => `${u.code} · ${(language === 'bn' && u.name_bn) || u.name_en}`;
