import { useMutation, useQuery, useQueryClient, keepPreviousData } from '@tanstack/react-query';
import { apiBlob, apiFetch } from './client';
import { saveBlob } from './imports';
import type { Page } from './paged';

// Labels and barcodes (docs/API.md, sub-phase 7.1).

export const LABEL_FIELDS = [
  'name',
  'value',
  'code',
  'sku',
  'category',
  'lot_no',
  'expiry_date',
  'serial_no',
  'location_path',
] as const;
export type TargetType = 'ITEM' | 'LOT' | 'UNIT' | 'LOCATION';
export interface LabelTarget {
  type: TargetType;
  id: string;
}

export interface LabelTemplateBody {
  code: string;
  name_en: string;
  name_bn: string;
  layout: 'SINGLE' | 'SHEET';
  width_mm: string;
  height_mm: string;
  columns: number;
  rows: number;
  symbology: 'CODE128' | 'QR' | 'BOTH';
  language: 'en' | 'bn' | 'both';
  fields: string[];
  is_active: boolean;
}
export interface LabelTemplate extends LabelTemplateBody {
  id: string;
  version: number;
}

export interface PrintJob {
  id: string;
  created_at: string;
  template_code: string;
  format: 'PDF' | 'ZPL';
  label_count: number;
  printed_by: string;
}

export interface Identifier {
  id: string;
  technology: string;
  value: string;
  is_internal: boolean;
  is_primary: boolean;
  is_active: boolean;
}

export const useLabelTemplates = () =>
  useQuery({
    queryKey: ['label-templates'],
    queryFn: () =>
      apiFetch<Page<LabelTemplate>>('/api/v1/label-templates/', { query: { page_size: 100 } }),
  });

export function useSaveTemplate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ template, body }: { template?: LabelTemplate; body: LabelTemplateBody }) =>
      template
        ? apiFetch<LabelTemplate>(`/api/v1/label-templates/${template.id}/`, {
            method: 'PATCH',
            body,
            ifMatch: `"${template.version}"`,
          })
        : apiFetch<LabelTemplate>('/api/v1/label-templates/', { method: 'POST', body }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['label-templates'] }),
  });
}

export const usePreview = (body: LabelTemplateBody | null) =>
  useQuery({
    queryKey: ['label-preview', body],
    enabled: body !== null,
    placeholderData: keepPreviousData,
    retry: false,
    queryFn: () => apiFetch<{ html: string }>('/api/v1/labels/preview/', { method: 'POST', body }),
  });

export function usePrintLabels() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: {
      template: string;
      format: 'PDF' | 'ZPL';
      copies: number;
      targets: LabelTarget[];
    }) => {
      const blob = await apiBlob('/api/v1/labels/print/', { method: 'POST', body });
      if (blob) saveBlob(blob, body.format === 'PDF' ? 'labels.pdf' : 'labels.zpl');
    },
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: ['label-jobs'] }),
        client.invalidateQueries({ queryKey: ['identifiers'] }),
      ]),
  });
}

export const usePrintJobs = (params: Record<string, string | number | undefined>) =>
  useQuery({
    queryKey: ['label-jobs', params],
    queryFn: () => apiFetch<Page<PrintJob>>('/api/v1/labels/jobs/', { query: params }),
  });

export const useIdentifiers = (targetId: string) =>
  useQuery({
    queryKey: ['identifiers', targetId],
    queryFn: () =>
      apiFetch<Page<Identifier>>('/api/v1/identifiers/', {
        query: { target_id: targetId, is_active: 'true', page_size: 100 },
      }),
  });

export function useIdentifierActions(targetId: string) {
  const client = useQueryClient();
  const onSuccess = () => client.invalidateQueries({ queryKey: ['identifiers', targetId] });
  return {
    add: useMutation({
      mutationFn: (value: string) =>
        apiFetch<Identifier>('/api/v1/identifiers/', {
          method: 'POST',
          body: { target_type: 'ITEM', target_id: targetId, technology: 'BARCODE', value },
        }),
      onSuccess,
    }),
    remove: useMutation({
      mutationFn: (id: string) =>
        apiFetch<Identifier>(`/api/v1/identifiers/${id}/deactivate/`, { method: 'POST' }),
      onSuccess,
    }),
  };
}

// Identification policies (7.3).

export const TECHNOLOGIES = ['BARCODE', 'QR'] as const;
export const POLICY_VALUES = ['DISABLED', 'OPTIONAL', 'REQUIRED'] as const;
export type Technology = (typeof TECHNOLOGIES)[number];
export type PolicyValue = (typeof POLICY_VALUES)[number];
export type PolicyLevel = 'ORGANIZATION' | 'WAREHOUSE' | 'ITEM_TYPE' | 'ITEM';

export interface PolicyBody {
  technology: Technology;
  level: PolicyLevel;
  target_id: string | null;
  value: PolicyValue;
}
export interface Policy extends PolicyBody {
  id: string;
  target_label: string;
}

const POLICIES = '/api/v1/identification-policies/';

export const usePolicies = () =>
  useQuery({
    queryKey: ['identification-policies'],
    queryFn: () => apiFetch<Page<Policy>>(POLICIES, { query: { page_size: 200 } }),
  });

export function useSetPolicy() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: PolicyBody) => apiFetch<Policy>(POLICIES, { method: 'POST', body }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['identification-policies'] }),
  });
}

export function useRemovePolicy() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiFetch<void>(`${POLICIES}${id}/`, { method: 'DELETE' }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['identification-policies'] }),
  });
}
