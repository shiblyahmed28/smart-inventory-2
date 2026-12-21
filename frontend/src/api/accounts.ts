import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useActiveOrganizationId } from './organization';
import type { MePermission, MePreferences } from './me';

export interface UserRow {
  id: string;
  username: string;
  email: string;
  display_name: string;
  is_active: boolean;
  is_super_admin: boolean;
  last_login_at: string | null;
  designation: string;
  phone: string;
  photo_path: string;
  org_unit: string | null;
  employee: string | null;
}

export interface UserInput {
  username?: string;
  email: string;
  display_name: string;
  designation?: string;
  phone?: string;
  org_unit?: string | null;
  employee?: string | null;
  send_invite?: boolean;
}

export interface Employee {
  id: string;
  employee_no: string;
  name_en: string;
  name_bn: string;
  designation: string;
  org_unit: string | null;
  phone: string;
  email: string;
  user: string | null;
  is_active: boolean;
}

export interface Membership {
  id: string;
  user: string;
  username: string;
  display_name: string;
  is_default: boolean;
  is_active: boolean;
  joined_at: string;
}

export interface Assignment {
  id: string;
  user: string;
  username: string;
  role: string;
  role_code: string;
  scope_mode: 'INHERIT' | 'ORGANIZATION' | 'ORG_UNIT' | 'WAREHOUSES';
  org_unit: string | null;
  /** The warehouses of a WAREHOUSES assignment (4.2); empty for the other modes. */
  warehouses?: { id: string; code: string }[];
  /** Added to / taken out of the unit of an ORG_UNIT assignment (CR-104). */
  extra_warehouses?: { id: string; code: string }[];
  excluded_warehouses?: { id: string; code: string }[];
  valid_from: string | null;
  valid_to: string | null;
  reason: string;
  is_active: boolean;
  revoked_at: string | null;
}

export interface EffectiveAccess {
  user: string;
  organization: string;
  is_super_admin: boolean;
  assignments: Assignment[];
  permissions: MePermission[];
}

export function useUser(id: string | undefined) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['users', org, 'detail', id],
    queryFn: () => apiFetch<UserRow>(`/api/v1/users/${id}/`),
    enabled: Boolean(id),
    meta: { silent: true },
  });
}

export function useEffectiveAccess(id: string | undefined, enabled = true) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['users', org, 'access', id],
    queryFn: () => apiFetch<EffectiveAccess>(`/api/v1/users/${id}/effective-access/`),
    enabled: Boolean(id) && enabled,
    meta: { silent: true },
  });
}

export function useUserActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: ['users'] });
  return {
    create: useMutation({
      mutationFn: (body: UserInput) =>
        apiFetch<UserRow & { invite_sent: boolean }>('/api/v1/users/', { method: 'POST', body }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: Partial<UserInput> & { id: string }) =>
        apiFetch<UserRow>(`/api/v1/users/${id}/`, { method: 'PATCH', body }),
      onSuccess: done,
    }),
    deactivate: useMutation({
      mutationFn: (id: string) =>
        apiFetch<UserRow>(`/api/v1/users/${id}/deactivate/`, { method: 'POST', body: {} }),
      onSuccess: done,
    }),
    reactivate: useMutation({
      mutationFn: (id: string) =>
        apiFetch<UserRow>(`/api/v1/users/${id}/reactivate/`, { method: 'POST', body: {} }),
      onSuccess: done,
    }),
    resetPassword: useMutation({
      mutationFn: (id: string) =>
        apiFetch<null>(`/api/v1/users/${id}/reset-password/`, { method: 'POST', body: {} }),
    }),
  };
}

export type EmployeeInput = Omit<Employee, 'id' | 'is_active' | 'employee_no'> & {
  employee_no?: string;
};

export function useEmployeeActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: ['employees'] });
  return {
    create: useMutation({
      mutationFn: (body: Partial<EmployeeInput>) =>
        apiFetch<Employee>('/api/v1/employees/', { method: 'POST', body }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: Partial<EmployeeInput> & { id: string }) =>
        apiFetch<Employee>(`/api/v1/employees/${id}/`, { method: 'PATCH', body }),
      onSuccess: done,
    }),
    deactivate: useMutation({
      mutationFn: (id: string) =>
        apiFetch<Employee>(`/api/v1/employees/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
    reactivate: useMutation({
      mutationFn: (id: string) =>
        apiFetch<Employee>(`/api/v1/employees/${id}/reactivate/`, { method: 'POST', body: {} }),
      onSuccess: done,
    }),
  };
}

export function useMembershipsOf(userId: string | undefined) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['memberships', org, userId],
    queryFn: () =>
      apiFetch<{ results: Membership[] }>('/api/v1/memberships/', { query: { user: userId } }),
    enabled: Boolean(userId),
    meta: { silent: true },
  });
}

export const updatePreferences = (body: Partial<MePreferences>) =>
  apiFetch<MePreferences>('/api/v1/me/preferences/', { method: 'PATCH', body });
