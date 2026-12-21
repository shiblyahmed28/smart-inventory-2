import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useActiveOrganizationId } from './organization';
import type { Page } from './paged';

export interface AppNotification {
  id: string;
  event_type: string;
  title: string;
  body: string;
  link: string;
  read_at: string | null;
  created_at: string;
}

export type Channel = 'IN_APP' | 'EMAIL';
export const CHANNELS: Channel[] = ['IN_APP', 'EMAIL'];

export interface EventType {
  code: string;
  name_en: string;
  name_bn: string;
  subject_only: boolean;
  variables: string[];
  templates: Record<'en' | 'bn', { subject: string; body: string }>;
}

export interface Recipients {
  event_user?: boolean;
  roles?: string[];
  warehouse_roles?: string[];
  users?: string[];
  emails?: string[];
}

export interface Rule {
  id: string;
  event_type: string;
  name: string;
  channels: Channel[];
  recipients: Recipients;
  throttle_minutes: number;
  is_active: boolean;
}

export type RuleInput = Omit<Rule, 'id' | 'is_active'>;

export interface Template {
  id: string;
  event_type: string;
  channel: Channel;
  language: 'en' | 'bn';
  subject: string;
  body: string;
}

export interface Delivery {
  id: string;
  event_type: string;
  channel: Channel;
  recipient: string;
  subject: string;
  status: 'QUEUED' | 'SENT' | 'FAILED' | 'SKIPPED';
  attempts: number;
  error: string;
  created_at: string;
}

export interface EmailConfig {
  configured: boolean;
  has_password: boolean;
  host?: string;
  port?: number;
  security?: 'NONE' | 'TLS' | 'SSL';
  username?: string;
  from_email?: string;
  from_name?: string;
  reply_to?: string;
  admin_bcc?: string;
  timeout?: number;
  is_active?: boolean;
}

export type EmailConfigInput = Omit<EmailConfig, 'configured' | 'has_password'> & {
  password?: string;
};

const POLL_MS = 60_000;

export function useUnreadCount() {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['notifications', org, 'unread'],
    queryFn: () => apiFetch<{ count: number }>('/api/v1/notifications/unread-count/'),
    refetchInterval: POLL_MS,
    meta: { silent: true },
  });
}

export function useRecentNotifications(enabled: boolean) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['notifications', org, 'recent'],
    queryFn: () =>
      apiFetch<Page<AppNotification>>('/api/v1/notifications/', { query: { page_size: 10 } }),
    enabled,
    staleTime: 0,
    meta: { silent: true },
  });
}

export function useReadActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: ['notifications'] });
  return {
    read: useMutation({
      mutationFn: (id: string) =>
        apiFetch<AppNotification>(`/api/v1/notifications/${id}/read/`, {
          method: 'POST',
          body: {},
        }),
      onSuccess: done,
    }),
    readAll: useMutation({
      mutationFn: () =>
        apiFetch<null>('/api/v1/notifications/read-all/', { method: 'POST', body: {} }),
      onSuccess: done,
    }),
  };
}

export function useEventTypes() {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['event-types', org],
    queryFn: () => apiFetch<EventType[]>('/api/v1/event-types/'),
    meta: { silent: true },
  });
}

export function useRuleActions() {
  const client = useQueryClient();
  const done = () => client.invalidateQueries({ queryKey: ['notification-rules'] });
  return {
    create: useMutation({
      mutationFn: (body: RuleInput) =>
        apiFetch<Rule>('/api/v1/notification-rules/', { method: 'POST', body }),
      meta: { silent: true },
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: Omit<RuleInput, 'event_type'> & { id: string }) =>
        apiFetch<Rule>(`/api/v1/notification-rules/${id}/`, { method: 'PATCH', body }),
      meta: { silent: true },
      onSuccess: done,
    }),
    setActive: useMutation({
      mutationFn: ({ id, active }: { id: string; active: boolean }) =>
        active
          ? apiFetch<Rule>(`/api/v1/notification-rules/${id}/reactivate/`, {
              method: 'POST',
              body: {},
            })
          : apiFetch<Rule>(`/api/v1/notification-rules/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
  };
}

export function useTemplates() {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['notification-templates', org],
    queryFn: () =>
      apiFetch<Page<Template>>('/api/v1/notification-templates/', { query: { page_size: 200 } }),
    meta: { silent: true },
  });
}

export function useTemplateActions() {
  const client = useQueryClient();
  const done = () => client.invalidateQueries({ queryKey: ['notification-templates'] });
  return {
    create: useMutation({
      mutationFn: (body: Omit<Template, 'id'>) =>
        apiFetch<Template>('/api/v1/notification-templates/', { method: 'POST', body }),
      meta: { silent: true },
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: { id: string; subject: string; body: string }) =>
        apiFetch<Template>(`/api/v1/notification-templates/${id}/`, { method: 'PATCH', body }),
      meta: { silent: true },
      onSuccess: done,
    }),
    restore: useMutation({
      mutationFn: (id: string) =>
        apiFetch<null>(`/api/v1/notification-templates/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
    preview: useMutation({
      mutationFn: (body: { event_type: string; subject: string; body: string }) =>
        apiFetch<{ subject: string; body: string }>('/api/v1/notification-templates/preview/', {
          method: 'POST',
          body,
        }),
      meta: { silent: true },
    }),
  };
}

export function useEmailConfig() {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['email-config', org],
    queryFn: () => apiFetch<EmailConfig>('/api/v1/email-config/'),
    meta: { silent: true },
  });
}

export function useEmailConfigActions() {
  const client = useQueryClient();
  return {
    save: useMutation({
      mutationFn: (body: EmailConfigInput) =>
        apiFetch<EmailConfig>('/api/v1/email-config/', { method: 'PUT', body }),
      meta: { silent: true },
      onSuccess: () => client.invalidateQueries({ queryKey: ['email-config'] }),
    }),
    test: useMutation({
      mutationFn: (to: string) =>
        apiFetch<{ sent: boolean; error: string }>('/api/v1/email-config/test/', {
          method: 'POST',
          body: to ? { to } : {},
        }),
      meta: { silent: true },
    }),
  };
}
