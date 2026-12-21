import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useActiveOrganizationId } from './organization';

export type SettingLevel = 'ORGANIZATION' | 'SYSTEM';

export interface Setting {
  key: string;
  module: string;
  type: 'bool' | 'int' | 'text' | 'choice' | 'multi_choice';
  name_en: string;
  name_bn: string;
  help_en: string;
  help_bn: string;
  levels: string[];
  choices: string[];
  minimum: number | null;
  maximum: number | null;
  is_secret: boolean;
  has_value: boolean;
  value: unknown;
  default: unknown;
  source: string;
}

export interface FeatureFlag {
  key: string;
  name_en: string;
  name_bn: string;
  enabled: boolean;
  source: string;
}

export interface Term {
  id: string;
  key: string;
  text_en: string;
  text_bn: string;
}

export interface NumberSeries {
  id: string;
  doc_type: string;
  fiscal_year: string;
  period: string;
  warehouse: string | null;
  prefix: string;
  pattern: string;
  reset: 'FISCAL_YEAR' | 'MONTH' | 'NEVER';
  digits: 'latin' | 'bangla';
  next_value: number;
}

export function useDisplaySettingsQuery() {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['display-settings', org],
    queryFn: () =>
      apiFetch<{
        date_format: string;
        bangla_digits: boolean;
        bangla_numbers?: string[];
        ft_in_units?: string[];
      }>('/api/v1/display-settings/'),
    staleTime: 5 * 60_000,
    meta: { silent: true },
  });
}

export function useSettings() {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['settings', org],
    queryFn: () => apiFetch<Setting[]>('/api/v1/settings/'),
    meta: { silent: true },
  });
}

export function useChangeSetting() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ key, level, value }: { key: string; level: SettingLevel; value: unknown }) =>
      apiFetch<Setting>(`/api/v1/settings/${key}/`, { method: 'PUT', body: { level, value } }),
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: ['settings'] }),
        client.invalidateQueries({ queryKey: ['display-settings'] }),
      ]),
  });
}

export function useFeatureFlags() {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['feature-flags', org],
    queryFn: () => apiFetch<FeatureFlag[]>('/api/v1/feature-flags/'),
    meta: { silent: true },
  });
}

export function useChangeFeatureFlag() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ key, enabled }: { key: string; enabled: boolean | null }) =>
      apiFetch<FeatureFlag>(`/api/v1/feature-flags/${key}/`, {
        method: 'PUT',
        body: { level: 'ORGANIZATION', enabled },
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['feature-flags'] }),
  });
}

export function useTerminology(enabled = true) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['terminology', org],
    queryFn: () => apiFetch<Term[]>('/api/v1/terminology/'),
    enabled,
    meta: { silent: true },
  });
}

export function useTermActions() {
  const client = useQueryClient();
  const done = () => client.invalidateQueries({ queryKey: ['terminology'] });
  return {
    create: useMutation({
      mutationFn: (body: Omit<Term, 'id'>) =>
        apiFetch<Term>('/api/v1/terminology/', { method: 'POST', body }),
      meta: { silent: true },
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: { id: string; text_en: string; text_bn: string }) =>
        apiFetch<Term>(`/api/v1/terminology/${id}/`, { method: 'PATCH', body }),
      meta: { silent: true },
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) =>
        apiFetch<null>(`/api/v1/terminology/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
  };
}

export function useNumberSeriesActions() {
  const client = useQueryClient();
  const done = () => client.invalidateQueries({ queryKey: ['number-series'] });
  return {
    create: useMutation({
      mutationFn: (
        body: Pick<NumberSeries, 'doc_type' | 'prefix'> &
          Partial<Pick<NumberSeries, 'pattern' | 'reset' | 'digits'>>,
      ) => apiFetch<NumberSeries>('/api/v1/number-series/', { method: 'POST', body }),
      meta: { silent: true },
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({
        id,
        ...body
      }: Pick<NumberSeries, 'id' | 'prefix' | 'pattern' | 'reset' | 'digits'>) =>
        apiFetch<NumberSeries>(`/api/v1/number-series/${id}/`, { method: 'PATCH', body }),
      meta: { silent: true },
      onSuccess: done,
    }),
  };
}
