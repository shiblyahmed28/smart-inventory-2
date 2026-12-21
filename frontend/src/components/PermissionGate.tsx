import type { ReactNode } from 'react';
import { useCan } from '@/auth/useCan';

/** Shows its children only when the user holds the permission. Convenience only: the API rejects the call anyway. */
export function PermissionGate({
  permission,
  scopeId,
  fallback = null,
  children,
}: {
  permission: string;
  scopeId?: string;
  fallback?: ReactNode;
  children: ReactNode;
}) {
  const can = useCan();
  return <>{can(permission, scopeId) ? children : fallback}</>;
}
