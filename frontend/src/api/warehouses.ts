import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useActiveOrganizationId } from './organization';
import { useAllRows } from './paged';

// The warehouses API (docs/API.md, "Warehouses"). Every list is the active organization's and only holds the
// warehouses the signed-in person reaches; the server answers 404 for the rest.

export const WAREHOUSE_TYPES = [
  'CENTRAL',
  'REGIONAL',
  'DEPOT',
  'WARD',
  'SITE',
  'VIRTUAL_TRANSIT',
  'QUARANTINE',
] as const;
export type WarehouseType = (typeof WAREHOUSE_TYPES)[number];
export const OPERATIONAL_STATUSES = ['ACTIVE', 'MAINTENANCE', 'BLOCKED', 'INACTIVE'] as const;
export type OperationalStatus = (typeof OPERATIONAL_STATUSES)[number];

export interface Warehouse {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
  warehouse_type: WarehouseType;
  status: OperationalStatus;
  is_active: boolean;
  org_unit: string | null;
  org_unit_code: string | null;
  address: string;
  latitude: string | null;
  longitude: string | null;
  location_count: number;
  /** The organization's own warehouse fields, `{code: value}` (set up under Custom fields). */
  custom_fields: Record<string, unknown>;
}

export interface WarehouseInput {
  code?: string;
  name_en: string;
  name_bn?: string;
  warehouse_type?: WarehouseType;
  org_unit?: string | null;
  address?: string;
  latitude?: string | null;
  longitude?: string | null;
  status?: OperationalStatus;
  custom_fields?: Record<string, unknown>;
}

export interface LocationNode {
  id: string;
  warehouse: string;
  parent: string | null;
  code: string;
  full_code: string;
  name_en: string;
  name_bn: string;
  depth: number;
  level_name_en: string | null;
  level_name_bn: string | null;
  status: OperationalStatus;
  is_active: boolean;
  system_type: string;
  is_virtual: boolean;
  is_pickable: boolean;
  is_receivable: boolean;
  capacity_qty: string | null;
  capacity_uom: string | null;
  capacity_uom_code: string | null;
  capacity_weight: string | null;
  capacity_volume: string | null;
  children: LocationNode[];
}

export interface LocationInput {
  warehouse?: string;
  parent?: string | null;
  code?: string;
  name_en?: string;
  name_bn?: string;
  is_pickable?: boolean;
  is_receivable?: boolean;
  capacity_qty?: string | null;
  capacity_uom?: string | null;
  capacity_weight?: string | null;
  capacity_volume?: string | null;
  status?: OperationalStatus;
}

export interface BulkLevel {
  prefix?: string;
  start?: number;
  end?: number;
  width?: number;
  codes?: string[];
}
export interface BulkRequest {
  warehouse: string;
  parent?: string | null;
  levels: BulkLevel[];
  skip_existing?: boolean;
  preview?: boolean;
}
export interface BulkResult {
  count: number;
  existing: number;
  preview: boolean;
  full_codes: string[];
}

export interface LocationLevel {
  id: string | null;
  warehouse: string | null;
  depth: number;
  name_en: string;
  name_bn: string;
  in_use: boolean;
}

export interface TeamMember {
  user: string;
  username: string;
  display_name: string;
  assignment: string;
  scope_mode: string;
  valid_from: string | null;
  valid_to: string | null;
}
export interface TeamGroup {
  role: { id: string; code: string; name_en: string; name_bn: string };
  members: TeamMember[];
}

export const ABC_CLASSES = ['A', 'B', 'C'] as const;
export interface ItemPolicy {
  id: string;
  item: string;
  item_code: string;
  item_name_en: string;
  item_name_bn: string;
  warehouse: string;
  warehouse_code: string;
  is_allowed: boolean;
  min_qty: string | null;
  max_qty: string | null;
  reorder_point: string | null;
  reorder_qty: string | null;
  lead_time_days: number | null;
  default_location: string | null;
  default_location_code: string | null;
  abc_class: '' | (typeof ABC_CLASSES)[number];
}
export type ItemPolicyInput = Partial<
  Pick<
    ItemPolicy,
    | 'is_allowed'
    | 'min_qty'
    | 'max_qty'
    | 'reorder_point'
    | 'reorder_qty'
    | 'lead_time_days'
    | 'default_location'
    | 'abc_class'
  >
> & { item?: string; warehouse?: string };

export interface TypeRule {
  id: string;
  item_type: string;
  item_type_code: string;
  item_type_name_en: string;
  warehouse: string;
  warehouse_code: string;
  is_allowed: boolean;
}

export const warehouseName = (
  w: { code: string; name_en: string; name_bn: string },
  lang: string,
) => `${w.code} · ${(lang === 'bn' && w.name_bn) || w.name_en}`;

const BASE = '/api/v1/warehouses/';

/** One warehouse by id (404 when it is out of the caller's scope or not theirs). */
export function useWarehouse(id: string | undefined) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['warehouses', org, 'one', id],
    queryFn: () => apiFetch<Warehouse>(`${BASE}${id}/`),
    enabled: Boolean(id),
    meta: { silent: true },
  });
}

/** Every warehouse the caller reaches (a small list: pickers, filters, the setup check). */
export function useAllWarehouses(enabled = true) {
  return useAllRows<Warehouse>('warehouses', BASE, { ordering: 'code' }, enabled);
}

export function useWarehouseActions() {
  const client = useQueryClient();
  const done = () => {
    void client.invalidateQueries({ queryKey: ['warehouses'] });
    void client.invalidateQueries({ queryKey: ['setup-count'] });
    void client.invalidateQueries({ queryKey: ['me'] }); // a new warehouse can enter the caller's own scope
  };
  return {
    create: useMutation({
      mutationFn: (body: WarehouseInput) => apiFetch<Warehouse>(BASE, { method: 'POST', body }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: Partial<WarehouseInput> & { id: string }) =>
        apiFetch<Warehouse>(`${BASE}${id}/`, { method: 'PATCH', body }),
      onSuccess: done,
    }),
    deactivate: useMutation({
      mutationFn: (id: string) => apiFetch<Warehouse>(`${BASE}${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
    reactivate: useMutation({
      mutationFn: (id: string) =>
        apiFetch<Warehouse>(`${BASE}${id}/reactivate/`, { method: 'POST', body: {} }),
      onSuccess: done,
    }),
  };
}

/** The location tree of one warehouse, system locations first. */
export function useLocationTree(warehouse: string | undefined, includeInactive: boolean) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['locations', org, 'tree', warehouse, includeInactive],
    queryFn: () =>
      apiFetch<LocationNode[]>(`${BASE}${warehouse}/locations/`, {
        query: { include_inactive: includeInactive ? 1 : undefined },
      }),
    enabled: Boolean(warehouse),
    meta: { silent: true },
  });
}

export function useLocationActions() {
  const client = useQueryClient();
  const done = () => {
    void client.invalidateQueries({ queryKey: ['locations'] });
    void client.invalidateQueries({ queryKey: ['warehouses'] }); // the location count
    void client.invalidateQueries({ queryKey: ['setup-count'] });
  };
  return {
    create: useMutation({
      mutationFn: (body: LocationInput) =>
        apiFetch<LocationNode>('/api/v1/locations/', { method: 'POST', body }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: Partial<LocationInput> & { id: string }) =>
        apiFetch<LocationNode>(`/api/v1/locations/${id}/`, { method: 'PATCH', body }),
      onSuccess: done,
    }),
    move: useMutation({
      mutationFn: ({ id, parent }: { id: string; parent: string | null }) =>
        apiFetch<LocationNode>(`/api/v1/locations/${id}/move/`, {
          method: 'POST',
          body: { parent },
        }),
      onSuccess: done,
    }),
    deactivate: useMutation({
      mutationFn: (id: string) => apiFetch(`/api/v1/locations/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
    reactivate: useMutation({
      mutationFn: (id: string) =>
        apiFetch(`/api/v1/locations/${id}/reactivate/`, { method: 'POST', body: {} }),
      onSuccess: done,
    }),
    bulk: useMutation({
      mutationFn: (body: BulkRequest) =>
        apiFetch<BulkResult>('/api/v1/locations/bulk/', { method: 'POST', body }),
      // a preview writes nothing, so only a real run refreshes the tree
      onSuccess: (_result, body) => {
        if (!body.preview) done();
      },
    }),
  };
}

/** The level names that apply to a warehouse (or the organization's set when no warehouse is given). */
export function useLocationLevels(warehouse: string | null | undefined) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['location-levels', org, warehouse ?? 'organization'],
    queryFn: () =>
      apiFetch<{ results: LocationLevel[] } | LocationLevel[]>('/api/v1/location-levels/', {
        query: { warehouse: warehouse ?? undefined },
      }).then((r) => (Array.isArray(r) ? r : r.results)),
    meta: { silent: true },
  });
}

export function useSaveLevels() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      warehouse?: string | null;
      levels: { name_en: string; name_bn?: string }[];
    }) => apiFetch<unknown>('/api/v1/location-levels/', { method: 'PUT', body }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['location-levels'] });
      void client.invalidateQueries({ queryKey: ['locations'] });
    },
  });
}

export function useTeam(warehouse: string | undefined, includeOrganizationWide: boolean) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['warehouse-team', org, warehouse, includeOrganizationWide],
    queryFn: () =>
      apiFetch<TeamGroup[]>(`${BASE}${warehouse}/team/`, {
        query: { include_organization_wide: includeOrganizationWide ? 1 : undefined },
      }),
    enabled: Boolean(warehouse),
    meta: { silent: true },
  });
}

export function useItemPolicies(
  warehouse: string | undefined,
  params: { search?: string; page: number; page_size: number },
) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['item-policies', org, warehouse, params],
    queryFn: () =>
      apiFetch<{ count: number; results: ItemPolicy[] }>('/api/v1/item-warehouse-policies/', {
        query: { warehouse, ...params, search: params.search || undefined },
      }),
    enabled: Boolean(warehouse),
    meta: { silent: true },
  });
}

export function usePolicyActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: ['item-policies'] });
  return {
    create: useMutation({
      mutationFn: (body: ItemPolicyInput) =>
        apiFetch<ItemPolicy>('/api/v1/item-warehouse-policies/', { method: 'POST', body }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: ItemPolicyInput & { id: string }) =>
        apiFetch<ItemPolicy>(`/api/v1/item-warehouse-policies/${id}/`, { method: 'PATCH', body }),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) =>
        apiFetch<null>(`/api/v1/item-warehouse-policies/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
  };
}

const MAX_PAGES = 50; // 10,000 rules: a stop for a server that never ends its list

export function useTypeRules(warehouse: string | undefined) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['type-rules', org, warehouse],
    // one rule per item type and warehouse: read every page, so a long list is never quietly cut at 200
    queryFn: async ({ signal }) => {
      const results: TypeRule[] = [];
      for (let page = 1; page <= MAX_PAGES; page += 1) {
        const body = await apiFetch<{ results: TypeRule[]; next: string | null }>(
          '/api/v1/item-type-warehouse-rules/',
          { query: { warehouse, page_size: 200, page }, signal },
        );
        results.push(...body.results);
        if (!body.next) break;
      }
      return { results };
    },
    enabled: Boolean(warehouse),
    meta: { silent: true },
  });
}

export function useRuleActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: ['type-rules'] });
  return {
    create: useMutation({
      mutationFn: (body: { item_type: string; warehouse: string; is_allowed: boolean }) =>
        apiFetch<TypeRule>('/api/v1/item-type-warehouse-rules/', { method: 'POST', body }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, is_allowed }: { id: string; is_allowed: boolean }) =>
        apiFetch<TypeRule>(`/api/v1/item-type-warehouse-rules/${id}/`, {
          method: 'PATCH',
          body: { is_allowed },
        }),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) =>
        apiFetch<null>(`/api/v1/item-type-warehouse-rules/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
  };
}
