import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useStockQuery } from './inventory';

// Dashboards (docs/API.md, sub-phase 8.1).

export type WidgetKind = 'kpi' | 'chart' | 'list';

export interface WidgetInfo {
  code: string;
  title_en: string;
  title_bn: string;
  kind: WidgetKind;
  params: string[];
}

export interface Placed {
  code: string;
  x: number;
  y: number;
  w: number;
  h: number;
  hidden: boolean;
}

export interface SavedFilters {
  days?: number;
  warehouses?: string[];
  category?: string | null;
}

export interface Dashboard {
  code: string;
  title_en: string;
  title_bn: string;
  widgets: WidgetInfo[];
  layout: Placed[];
  layout_source: 'user' | 'role' | 'default';
  filters: SavedFilters;
  warehouses: { id: string; code: string; name_en: string; name_bn: string }[];
}

export interface Named {
  code: string;
  name_en: string;
  name_bn: string;
}

export interface WidgetData {
  value?: number | string | null;
  days?: number;
  hidden?: boolean;
  bucket?: 'day' | 'month';
  points?: { date: string; receipts: number | string; issues: number | string }[];
  rows?: Record<string, string | number | null>[];
}

export interface WidgetAnswer {
  code: string;
  kind: WidgetKind;
  date_from: string;
  date_to: string;
  data: WidgetData;
}

export const useDashboards = () =>
  useStockQuery<{ results: Dashboard[] }>('dashboards', '/api/v1/dashboards/');

export const useWidgetData = (code: string, query: Record<string, string | string[] | undefined>) =>
  useStockQuery<WidgetAnswer>('widget', `/api/v1/dashboard-widgets/${code}/data/`, query);

export function useLayoutActions(code: string) {
  const client = useQueryClient();
  const done = () => client.invalidateQueries({ queryKey: ['dashboards'] });
  const path = `/api/v1/dashboards/${code}/layout/`;
  return {
    save: useMutation({
      mutationFn: (body: { layout: Placed[]; filters: SavedFilters }) =>
        apiFetch<void>(path, { method: 'PATCH', body }),
      onSuccess: done,
    }),
    saveForRole: useMutation({
      mutationFn: (body: { role: string; layout: Placed[]; filters: SavedFilters }) =>
        apiFetch<void>(`/api/v1/dashboards/${code}/role-layout/`, { method: 'PATCH', body }),
      onSuccess: done,
    }),
    reset: useMutation({
      mutationFn: () => apiFetch<void>(path, { method: 'DELETE' }),
      onSuccess: done,
    }),
  };
}
