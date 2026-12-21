import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiBlob, apiFetch, apiUpload } from './client';
import { newIdempotencyKey } from './idempotency';
import { useActiveOrganizationId } from './organization';
import { usePagedList } from './paged';
import type { ListParams, Page } from './paged';

// Excel import / export (docs/API.md, "Imports"). One permission, `imports.job.run`, opens all of it.

export const IMPORT_MODES = ['ALL_OR_NOTHING', 'PER_ROW'] as const;
export type ImportMode = (typeof IMPORT_MODES)[number];
export type ImportStatus =
  'UPLOADED' | 'VALIDATING' | 'VALIDATED' | 'COMMITTING' | 'COMPLETED' | 'FAILED' | 'DISCARDED';
export type RowOutcome = 'PENDING' | 'CREATE' | 'UPDATE' | 'UNCHANGED' | 'ERROR';

export interface ImportColumn {
  key: string;
  en: string;
  bn: string;
  kind: string;
  required: boolean;
  example: string;
}
export interface ImportEntityInfo {
  key: string;
  label_en: string;
  label_bn: string;
  can_export?: boolean;
  columns: ImportColumn[];
}
export interface ImportWarning {
  code: string;
  message_en: string;
  message_bn: string;
}
export interface ImportJob {
  id: string;
  entity: string;
  mode: ImportMode;
  status: ImportStatus;
  file_name: string;
  file_hash: string;
  columns: string[];
  row_count: number;
  created_count: number;
  updated_count: number;
  unchanged_count: number;
  error_count: number;
  warnings: ImportWarning[];
  failure: string;
  validated_at: string | null;
  committed_at: string | null;
  created_at: string;
  created_by_name: string;
}
export interface ImportRowError {
  column: string;
  code: string;
  message_en: string;
  message_bn: string;
}
export interface ImportRow {
  id: string;
  row_number: number;
  data: Record<string, string>;
  outcome: RowOutcome;
  errors: ImportRowError[];
  record_id: string | null;
}

const BUSY: ImportStatus[] = ['UPLOADED', 'VALIDATING', 'COMMITTING'];
export const isBusy = (status: ImportStatus | undefined) => !!status && BUSY.includes(status);

export function useImportEntities(enabled = true) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['import-entities', org],
    queryFn: () => apiFetch<ImportEntityInfo[]>('/api/v1/import-entities/'),
    enabled,
    staleTime: 5 * 60_000,
    meta: { silent: true },
  });
}

export const useImportJobs = (params: ListParams, enabled = true) =>
  usePagedList<ImportJob>('import-jobs', '/api/v1/import-jobs/', params, enabled);

/** One job; refreshed every 1.5 s while it is being checked or imported in the background. */
export function useImportJob(id: string | null) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['import-job', org, id],
    queryFn: () => apiFetch<ImportJob>(`/api/v1/import-jobs/${id}/`),
    enabled: !!id,
    refetchInterval: (query) => (isBusy(query.state.data?.status) ? 1500 : false),
    meta: { silent: true },
  });
}

/** `status` is part of the key: the rows are re-read when the check or the import finishes, not before. */
export function useImportRows(
  id: string | null,
  outcome: RowOutcome | undefined,
  page: number,
  status: ImportStatus | undefined,
) {
  const org = useActiveOrganizationId();
  return useQuery({
    queryKey: ['import-rows', org, id, outcome ?? 'all', page, status],
    queryFn: () =>
      apiFetch<Page<ImportRow>>(`/api/v1/import-jobs/${id}/rows/`, {
        query: { outcome, page, page_size: 20 },
      }),
    enabled: !!id && !isBusy(status),
    meta: { silent: true },
  });
}

function useRefresh() {
  const client = useQueryClient();
  return () => {
    void client.invalidateQueries({ queryKey: ['import-jobs'] });
    void client.invalidateQueries({ queryKey: ['import-job'] });
    void client.invalidateQueries({ queryKey: ['import-rows'] });
  };
}

export function useUploadImport() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (v: { entity: string; mode: ImportMode; file: File }) => {
      const form = new FormData();
      form.append('entity', v.entity);
      form.append('mode', v.mode);
      form.append('file', v.file);
      return apiUpload<ImportJob>('/api/v1/import-jobs/', form, {
        idempotencyKey: newIdempotencyKey(),
      });
    },
    onSuccess: refresh,
  });
}

export function useImportAction(action: 'commit' | 'discard') {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (id: string) =>
      apiFetch<ImportJob>(`/api/v1/import-jobs/${id}/${action}/`, {
        method: 'POST',
        idempotencyKey: newIdempotencyKey(),
      }),
    onSuccess: refresh,
  });
}

/** Fetch a file with the bearer token and hand it to the browser as a download. */
export async function downloadFile(path: string, fileName: string): Promise<void> {
  const blob = await apiBlob(path);
  if (blob) saveBlob(blob, fileName);
}

/** Hand bytes to the browser as a download. */
export function saveBlob(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export const templatePath = (entity: string) => `/api/v1/import-templates/${entity.toLowerCase()}/`;
export const exportPath = (entity: string) => `/api/v1/import-exports/${entity.toLowerCase()}/`;
export const errorFilePath = (id: string) => `/api/v1/import-jobs/${id}/error-file/`;
