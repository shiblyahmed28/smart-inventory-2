import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch, apiFileOrJson } from './client';
import { downloadFile, saveBlob } from './imports';
import { useStockQuery } from './inventory';
import { useActiveOrganizationId } from './organization';

// Reports (docs/API.md, sub-phase 8.3).

export type ReportFormat = 'pdf' | 'xlsx' | 'csv';
export type ReportMode = 'separate' | 'combined';
export type ColumnType = 'text' | 'quantity' | 'money' | 'date' | 'datetime' | 'number';

export interface ReportColumn {
  key: string;
  name_en: string;
  name_bn: string;
  type: ColumnType;
  default: boolean;
  per_warehouse: boolean;
}

export interface ReportInfo {
  code: string;
  name_en: string;
  name_bn: string;
  supports_combined: boolean;
  warehouse_based: boolean;
  formats: ReportFormat[];
  columns: ReportColumn[];
  filters: {
    key: string;
    name_en: string;
    name_bn: string;
    type: string;
    required: boolean;
    choices?: { value: string; name_en: string; name_bn: string }[];
  }[];
  warehouses: { id: string; code: string; name_en: string; name_bn: string }[];
}

export interface ReportFilters {
  warehouses?: string[];
  category?: string;
  item?: string;
  date_from?: string;
  date_to?: string;
  days?: number;
  search?: string;
  receiver_type?: string;
  department?: string;
  purpose?: string;
}

export interface ReportChoice {
  columns?: string[];
  mode: ReportMode;
  filters: ReportFilters;
}

export interface ReportPage {
  columns: string[];
  mode: ReportMode;
  count: number;
  page: number;
  page_size: number;
  results: Record<string, string | null>[];
  totals: Record<string, string>;
}

export interface Execution {
  id: string;
  report: string;
  format: ReportFormat;
  status: 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED';
  row_count: number;
  file_name: string;
  failure: string;
  kept: boolean;
  created_at: string;
}

export interface SavedReport {
  id: string;
  report: string;
  name: string;
  params: ReportChoice;
}

export const useReports = (enabled = true) =>
  useStockQuery<{ results: ReportInfo[] }>('reports', '/api/v1/reports/', {}, enabled);

export function useReportPage(
  code: string,
  choice: ReportChoice,
  page: number,
  pageSize: number,
  enabled = true,
) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['report-page', org, code, choice, page, pageSize],
    queryFn: ({ signal }) =>
      apiFetch<ReportPage>(`/api/v1/reports/${code}/data/`, {
        method: 'POST',
        body: choice,
        query: { page, page_size: pageSize },
        signal,
      }),
    placeholderData: (previous) => previous,
    enabled,
    meta: { silent: true }, // the page shows its own error state
  });
}

/** Saves the file at once, or answers `true` when it is being made in the background. */
export function useExport(code: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: ReportChoice & { format: ReportFormat; language: string }) => {
      const answer = await apiFileOrJson<unknown>(`/api/v1/reports/${code}/export/`, body);
      if ('file' in answer) {
        saveBlob(answer.file, answer.name);
        return false;
      }
      return true;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ['report-executions'] }),
  });
}

export function useExecutions() {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['report-executions', org],
    queryFn: ({ signal }) =>
      apiFetch<{ results: Execution[] }>('/api/v1/report-executions/', { signal }),
    // while something is still being made, look again
    refetchInterval: (query) =>
      query.state.data?.results.some((x) => x.status === 'QUEUED' || x.status === 'RUNNING')
        ? 3000
        : false,
    meta: { silent: true },
  });
}

export function useDownload() {
  return useMutation({
    mutationFn: async (execution: Execution) => {
      const link = await apiFetch<{ url: string }>(
        `/api/v1/report-executions/${execution.id}/download-url/`,
        { method: 'POST' },
      );
      await downloadFile(link.url, execution.file_name);
    },
  });
}

export const useSavedReports = () =>
  useStockQuery<{ results: SavedReport[] }>('saved-reports', '/api/v1/saved-reports/');

export function useSavedReportActions() {
  const client = useQueryClient();
  const done = () => client.invalidateQueries({ queryKey: ['saved-reports'] });
  return {
    save: useMutation({
      mutationFn: (body: ReportChoice & { report: string; name: string }) =>
        apiFetch<SavedReport>('/api/v1/saved-reports/', { method: 'POST', body }),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) =>
        apiFetch<void>(`/api/v1/saved-reports/${id}/`, { method: 'DELETE' }),
      onSuccess: done,
    }),
  };
}
