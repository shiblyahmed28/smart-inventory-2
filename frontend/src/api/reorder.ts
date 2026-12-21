import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useStockQuery } from './inventory';
import type { Page } from './paged';

// Reorder warnings (docs/API.md, sub-phase 6.7).

export const REORDER_STATES = ['OPEN', 'ACKNOWLEDGED', 'RESOLVED'] as const;
export type ReorderState = (typeof REORDER_STATES)[number];

export interface ReorderEvent {
  id: string;
  item: string;
  item_code: string;
  item_name_en: string;
  item_name_bn: string;
  uom_code: string;
  warehouse: string;
  warehouse_code: string;
  state: ReorderState;
  available_at_trigger: string;
  reorder_point: string;
  reorder_qty: string | null;
  created_at: string;
  acknowledged_at: string | null;
  acknowledged_by_name: string | null;
  resolved_at: string | null;
}

const BASE = '/api/v1/reorder-events/';

export const useReorderEvents = (query: Record<string, string | number | undefined>) =>
  useStockQuery<Page<ReorderEvent>>('reorder-events', BASE, query);

export function useAcknowledge() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, key }: { id: string; key: string }) =>
      apiFetch<ReorderEvent>(`${BASE}${id}/acknowledge/`, {
        method: 'POST',
        body: {},
        idempotencyKey: key,
      }),
    onSuccess: () => void client.invalidateQueries(),
  });
}
