import type { Me } from '../api/me';
import { useMe } from '../api/me';

/**
 * Whether `me` holds `permission`, optionally inside one warehouse or organization unit. A super admin holds
 * everything. React is never the security boundary: this only hides things, the API rejects the call anyway.
 */
export function can(me: Me | undefined, permission: string, scopeId?: string): boolean {
  if (!me) return false;
  if (me.is_super_admin) return true;
  const held = me.permissions.find((p) => p.code === permission);
  if (!held) return false;
  if (scopeId === undefined || held.everything) return true;
  return held.warehouse_ids.includes(scopeId) || held.org_unit_ids.includes(scopeId);
}

export function useCan(): (permission: string, scopeId?: string) => boolean {
  const { data } = useMe();
  return (permission, scopeId) => can(data, permission, scopeId);
}
