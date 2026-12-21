import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useActiveOrganizationId } from './organization';
import { useAllRows } from './paged';

export { useAllRows };

// The master data API (docs/API.md, "Master data", "Suppliers and parties"). Every list is the active organization's.

export interface Master {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
  is_active: boolean;
}

export const UOM_CLASSES = [
  'COUNT',
  'WEIGHT',
  'LENGTH',
  'VOLUME',
  'AREA',
  'TIME',
  'OTHER',
] as const;
export interface Uom extends Master {
  symbol: string;
  uom_class: (typeof UOM_CLASSES)[number];
  decimals_allowed: boolean;
  display_format: 'decimal' | 'ft-in';
}

export interface UomConversion {
  id: string;
  from_uom: string;
  from_code: string;
  to_uom: string;
  to_code: string;
  factor: string;
  item: string | null;
  is_active: boolean;
}

export const TRACKING_MODES = ['BULK', 'LOT', 'SERIALIZED'] as const;
export type Tracking = (typeof TRACKING_MODES)[number];

export interface Category extends Master {
  parent: string | null;
  path: string;
  depth: number;
  sku_prefix: string;
}
export interface CategoryNode {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
  parent: string | null;
  depth: number;
  is_active: boolean;
  children: CategoryNode[];
}

export interface ItemType extends Master {
  default_tracking_mode: Tracking;
  default_uom: string | null;
  default_category: string | null;
  is_returnable_default: boolean;
  custody_days: number | null;
  sku_prefix: string;
}
export interface Brand extends Master {
  country: string;
}

export interface Supplier extends Master {
  contact_person: string;
  phone: string;
  mobile: string;
  email: string;
  address: string;
  tin: string;
  bin_no: string;
  rating: number | null;
  custom_fields: Record<string, unknown>;
}

export const PARTY_TYPES = [
  'USER',
  'EMPLOYEE',
  'DEPARTMENT',
  'OFFICE',
  'EXTERNAL_PERSON',
  'CONTRACTOR',
  'ORGANIZATION',
  'CUSTOMER',
  'OTHER',
] as const;
export type PartyType = (typeof PARTY_TYPES)[number];
export interface Party {
  id: string;
  party_type: PartyType;
  user: string | null;
  employee: string | null;
  org_unit: string | null;
  is_linked: boolean;
  /** The party's own name, or the linked record's current one. */
  name_en: string;
  name_bn: string;
  phone: string;
  email: string;
  address: string;
  notes: string;
  is_active: boolean;
}

export interface Item {
  id: string;
  sku: string;
  name_en: string;
  name_bn: string;
  description: string;
  category: string;
  item_type: string;
  brand: string | null;
  manufacturer: string | null;
  base_uom: string;
  purchase_uom: string;
  issue_uom: string;
  tracking_mode: Tracking;
  is_returnable: boolean;
  shelf_life_days: number | null;
  standard_cost: string | null;
  legacy_code: string | null;
  hs_code: string;
  has_movements: boolean;
  is_active: boolean;
  custom_fields: Record<string, unknown>;
}

export const FIELD_TYPES = ['TEXT', 'NUMBER', 'DATE', 'BOOL', 'CHOICE', 'MULTI', 'REF'] as const;
export type FieldType = (typeof FIELD_TYPES)[number];
export const FIELD_ENTITIES = [
  'ITEM',
  'ITEM_TYPE',
  'SUPPLIER',
  'WAREHOUSE',
  'LOT',
  'UNIT',
] as const;
export const REF_ENTITIES = ['ITEM', 'CATEGORY', 'BRAND', 'MANUFACTURER'] as const;
export interface FieldChoice {
  value: string;
  label_en: string;
  label_bn: string;
}
export interface CustomField {
  id: string;
  entity: (typeof FIELD_ENTITIES)[number];
  item_type: string | null;
  code: string;
  label_en: string;
  label_bn: string;
  data_type: FieldType;
  choices: FieldChoice[];
  ref_entity: string;
  is_required: boolean;
  is_unique: boolean;
  is_searchable: boolean;
  sort_order: number;
  is_active: boolean;
}

/** The name to show in the user's language (Bangla when there is one, else English). */
export const localName = (row: { name_en: string; name_bn: string }, language: string): string =>
  (language === 'bn' && row.name_bn) || row.name_en;
export const localLabel = (row: { label_en: string; label_bn: string }, language: string): string =>
  (language === 'bn' && row.label_bn) || row.label_en;

/** Create / change / deactivate / reactivate for any master resource (`/api/v1/<resource>/`). */
export function useMasterActions<Body extends object = Record<string, unknown>>(resource: string) {
  const client = useQueryClient();
  const base = `/api/v1/${resource}/`;
  const done = () => {
    void client.invalidateQueries({ queryKey: [resource] });
    // an item, a supplier or a category can also appear in pickers, trees and the checklist
    void client.invalidateQueries({ queryKey: ['category-tree'] });
    void client.invalidateQueries({ queryKey: ['setup-count'] });
  };
  return {
    create: useMutation({
      mutationFn: (body: Body) => apiFetch<{ id: string }>(base, { method: 'POST', body }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: Partial<Body> & { id: string }) =>
        apiFetch<{ id: string }>(`${base}${id}/`, { method: 'PATCH', body }),
      onSuccess: done,
    }),
    deactivate: useMutation({
      mutationFn: (id: string) => apiFetch(`${base}${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
    reactivate: useMutation({
      mutationFn: (id: string) =>
        apiFetch(`${base}${id}/reactivate/`, { method: 'POST', body: {} }),
      onSuccess: done,
    }),
  };
}

export function useCategoryTree(includeInactive: boolean) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['category-tree', org, includeInactive],
    queryFn: () =>
      apiFetch<CategoryNode[]>('/api/v1/categories/tree/', {
        query: { include_inactive: includeInactive ? 'true' : undefined },
      }),
    meta: { silent: true },
  });
}

export function useMoveCategory() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, parent }: { id: string; parent: string | null }) =>
      apiFetch(`/api/v1/categories/${id}/move/`, { method: 'POST', body: { parent } }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['category-tree'] });
      void client.invalidateQueries({ queryKey: ['categories'] });
      void client.invalidateQueries({ queryKey: ['items'] });
    },
  });
}

/** One record by id (an item, a supplier, a party, ...). */
export function useRecord<T>(resource: string, id: string | null | undefined) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: [resource, org, 'one', id],
    queryFn: () => apiFetch<T>(`/api/v1/${resource}/${id}/`),
    enabled: Boolean(id),
    meta: { silent: true },
  });
}

/** The active custom fields of one entity; for items, those that apply to `itemType` (or to every type). */
export function useCustomFields(entity: string, itemType?: string | null, enabled = true) {
  const rows = useAllRows<CustomField>(
    'custom-fields',
    '/api/v1/custom-fields/',
    { entity, is_active: 'true', ordering: 'sort_order' },
    enabled,
  );
  const fields = (rows.data?.results ?? []).filter(
    (f) => f.item_type === null || f.item_type === itemType,
  );
  return { ...rows, fields };
}

/** How many rows a list has (page size 1), for the setup checklist. */
export function useRowCount(path: string, enabled = true) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['setup-count', org, path],
    queryFn: async () =>
      (await apiFetch<{ count: number }>(path, { query: { page_size: 1 } })).count,
    enabled,
    meta: { silent: true },
    retry: false,
  });
}
