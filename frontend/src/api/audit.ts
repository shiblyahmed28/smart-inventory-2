import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';

export interface AuditEntry {
  id: string;
  actor: string | null;
  actor_type: 'USER' | 'SYSTEM' | 'API_CLIENT';
  action: string;
  object_type: string;
  object_id: string;
  object_repr: string;
  changes: Record<string, unknown> | null;
  ip: string | null;
  at: string;
}

export interface LoginEvent {
  id: string;
  user: string | null;
  username_attempted: string;
  event_type: string;
  ip: string | null;
  browser: string;
  os: string;
  device: string;
  geo_country: string | null;
  geo_city: string | null;
  at: string;
}

export interface ApiSession {
  id: string;
  user: string;
  username: string;
  started_at: string;
  last_seen_at: string;
  ip: string | null;
  user_agent: string;
}

export function useSessionActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: ['sessions'] });
  return {
    forceLogout: useMutation({
      mutationFn: (id: string) =>
        apiFetch<null>(`/api/v1/sessions/${id}/force-logout/`, { method: 'POST', body: {} }),
      onSettled: done,
    }),
    forceLogoutUser: useMutation({
      mutationFn: (userId: string) =>
        apiFetch<null>(`/api/v1/users/${userId}/force-logout/`, { method: 'POST', body: {} }),
      onSettled: done,
    }),
    endMine: useMutation({
      mutationFn: (id: string) =>
        apiFetch<null>(`/api/v1/me/sessions/${id}/end/`, { method: 'POST', body: {} }),
      onSettled: done,
    }),
  };
}
