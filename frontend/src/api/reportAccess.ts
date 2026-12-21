import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useStockQuery } from './inventory';

// Which role may see and export a report (docs/API.md "Report access", sub-phase 8.3).

export type ReportAction = 'view' | 'export_pdf' | 'export_xlsx' | 'export_csv';

export interface AccessRow {
  role: string;
  role_code: string;
  name_en: string;
  name_bn: string;
  actions: ReportAction[];
  is_default: boolean;
}

export const useReportAccess = (code: string) =>
  useStockQuery<{ results: AccessRow[] }>('report-access', `/api/v1/reports/${code}/access/`);

export function useSetReportAccess(code: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { role: string; actions: ReportAction[] }) =>
      apiFetch<void>(`/api/v1/reports/${code}/access/`, { method: 'PATCH', body }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['report-access'] }),
  });
}
