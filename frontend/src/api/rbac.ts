import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useActiveOrganizationId } from './organization';
import type { Assignment } from './accounts';

export interface PermissionDef {
  code: string;
  module: string;
  name_en: string;
  name_bn: string;
  is_sensitive: boolean;
}

export interface Role {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
  description: string;
  is_system: boolean;
  is_customized: boolean;
  is_active: boolean;
  default_scope_type: 'NONE' | 'ORGANIZATION' | 'ORG_UNIT' | 'WAREHOUSES';
  default_org_unit: string | null;
  /** Ids of the warehouses a WAREHOUSES-scoped role reaches by default (set through the API; no editor yet). */
  default_warehouses?: string[];
  permissions: string[];
}

export interface RoleInput {
  code?: string;
  name_en: string;
  name_bn?: string;
  description?: string;
  default_scope_type?: Role['default_scope_type'];
  permissions?: string[];
}

export interface AssignmentInput {
  user: string;
  role: string;
  scope_mode?: Assignment['scope_mode'];
  org_unit?: string | null;
  /** Warehouse ids; only with scope_mode WAREHOUSES (at least one). */
  warehouses?: string[];
  /** Warehouse ids added to / taken out of the unit; only with scope_mode ORG_UNIT. */
  extra_warehouses?: string[];
  excluded_warehouses?: string[];
  valid_from?: string | null;
  valid_to?: string | null;
  reason?: string;
}

export function usePermissionCatalogue(enabled = true) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['permissions', org],
    queryFn: () => apiFetch<PermissionDef[]>('/api/v1/permissions/'),
    enabled,
    staleTime: 5 * 60_000,
    meta: { silent: true },
  });
}

export function useRoleAssignments(roleId: string | undefined) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['role-assignments', org, 'role', roleId],
    queryFn: () =>
      apiFetch<{ results: Assignment[] }>('/api/v1/role-assignments/', {
        query: { role: roleId, is_active: true, page_size: 200 },
      }),
    enabled: Boolean(roleId),
    meta: { silent: true },
  });
}

export function useRoleActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: ['roles'] });
  return {
    create: useMutation({
      mutationFn: (body: RoleInput) => apiFetch<Role>('/api/v1/roles/', { method: 'POST', body }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: Partial<RoleInput> & { id: string }) =>
        apiFetch<Role>(`/api/v1/roles/${id}/`, { method: 'PATCH', body }),
      onSuccess: done,
    }),
    setPermissions: useMutation({
      mutationFn: ({ id, permissions }: { id: string; permissions: string[] }) =>
        apiFetch<{ permissions: string[] }>(`/api/v1/roles/${id}/permissions/`, {
          method: 'PUT',
          body: { permissions },
        }),
      onSuccess: done,
    }),
    deactivate: useMutation({
      mutationFn: (id: string) => apiFetch<Role>(`/api/v1/roles/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
    reactivate: useMutation({
      mutationFn: (id: string) =>
        apiFetch<Role>(`/api/v1/roles/${id}/reactivate/`, { method: 'POST', body: {} }),
      onSuccess: done,
    }),
  };
}

export function useAssignmentActions() {
  const client = useQueryClient();
  const done = () => {
    void client.invalidateQueries({ queryKey: ['role-assignments'] });
    void client.invalidateQueries({ queryKey: ['users'] });
    void client.invalidateQueries({ queryKey: ['me'] }); // may change the caller's own menu
  };
  return {
    create: useMutation({
      mutationFn: (body: AssignmentInput) =>
        apiFetch<Assignment>('/api/v1/role-assignments/', { method: 'POST', body }),
      onSuccess: done,
    }),
    revoke: useMutation({
      mutationFn: (id: string) =>
        apiFetch<Assignment>(`/api/v1/role-assignments/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
  };
}
