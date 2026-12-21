import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';

// Entitlement rules (docs/API.md "Entitlements", sub-phase 9.3).

export type EntitlementWho = 'ROLE' | 'DESIGNATION' | 'ORG_UNIT' | 'EMPLOYEE';
export type EntitlementPeriod = 'MONTH' | 'QUARTER' | 'YEAR' | 'FISCAL_YEAR';
export type EntitlementMode = 'WARN' | 'BLOCK' | 'EXTRA_APPROVAL';

export interface EntitlementRule {
  id: string;
  who_type: EntitlementWho;
  role: string | null;
  role_name: string | null;
  designation: string;
  org_unit: string | null;
  org_unit_name: string | null;
  employee: string | null;
  employee_name: string | null;
  item: string | null;
  item_code: string | null;
  item_name: string | null;
  category: string | null;
  category_name: string | null;
  qty: string;
  period: EntitlementPeriod;
  mode: EntitlementMode;
  extra_role: string | null;
  is_active: boolean;
}

export type EntitlementBody = Partial<
  Pick<
    EntitlementRule,
    | 'who_type'
    | 'role'
    | 'designation'
    | 'org_unit'
    | 'employee'
    | 'item'
    | 'category'
    | 'qty'
    | 'period'
    | 'mode'
    | 'extra_role'
  >
>;

const BASE = '/api/v1/entitlements/';

export function useEntitlementActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: ['entitlements'] });
  return {
    save: useMutation({
      mutationFn: (v: { id?: string; body: EntitlementBody; key: string }) =>
        apiFetch<EntitlementRule>(v.id ? `${BASE}${v.id}/` : BASE, {
          method: v.id ? 'PATCH' : 'POST',
          body: v.body,
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
    setActive: useMutation({
      mutationFn: (v: { id: string; active: boolean; key: string }) =>
        apiFetch<EntitlementRule>(v.active ? `${BASE}${v.id}/reactivate/` : `${BASE}${v.id}/`, {
          method: v.active ? 'POST' : 'DELETE',
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
  };
}
