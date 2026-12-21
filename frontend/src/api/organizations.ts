import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useActiveOrganizationId } from './organization';

export interface Organization {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
  legal_name: string;
  logo_path: string;
  brand_color: string;
  default_language: 'en' | 'bn';
  timezone: string;
  fiscal_year_start_month: number;
  base_currency: string;
  valuation_method: string;
  industry_profile: string;
  is_active: boolean;
}

export interface OrgUnitNode {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
  type: string;
  is_active: boolean;
  children: OrgUnitNode[];
}

export const ORG_UNIT_TYPES = [
  'HQ',
  'DIVISION',
  'DEPARTMENT',
  'ZONE',
  'WORKSHOP',
  'DEPOT',
  'OFFICE',
] as const;

export function useOrganization(id: string | null) {
  return useQuery({
    queryKey: ['organization', id],
    queryFn: () => apiFetch<Organization>(`/api/v1/organizations/${id}/`),
    enabled: id !== null,
    meta: { silent: true },
  });
}

export function useUpdateOrganization(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<Organization>) =>
      apiFetch<Organization>(`/api/v1/organizations/${id}/`, { method: 'PATCH', body }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['organization'] });
      void client.invalidateQueries({ queryKey: ['me'] });
    },
  });
}

export function useOrgUnitTree(includeInactive: boolean) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['org-units', org, 'tree', includeInactive],
    queryFn: () =>
      apiFetch<OrgUnitNode[]>('/api/v1/org-units/tree/', {
        query: { include_inactive: includeInactive ? 1 : undefined },
      }),
    meta: { silent: true },
  });
}

export interface OrgUnitInput {
  code?: string;
  name_en: string;
  name_bn?: string;
  type?: string;
  parent?: string | null;
}

export function useOrgUnitActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: ['org-units'] });
  return {
    create: useMutation({
      mutationFn: (body: OrgUnitInput) => apiFetch('/api/v1/org-units/', { method: 'POST', body }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: OrgUnitInput & { id: string }) =>
        apiFetch(`/api/v1/org-units/${id}/`, { method: 'PATCH', body }),
      onSuccess: done,
    }),
    move: useMutation({
      mutationFn: ({ id, parent }: { id: string; parent: string | null }) =>
        apiFetch(`/api/v1/org-units/${id}/move/`, { method: 'POST', body: { parent } }),
      onSuccess: done,
    }),
    deactivate: useMutation({
      mutationFn: (id: string) => apiFetch(`/api/v1/org-units/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
    reactivate: useMutation({
      mutationFn: (id: string) =>
        apiFetch(`/api/v1/org-units/${id}/reactivate/`, { method: 'POST', body: {} }),
      onSuccess: done,
    }),
  };
}
