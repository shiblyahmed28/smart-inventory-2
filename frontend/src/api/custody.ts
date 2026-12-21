import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useStockQuery } from './inventory';
import type { Page } from './paged';

// Custody of returnable items (docs/API.md, sub-phase 9.6). Quantities are decimal strings.

export const CUSTODY_STATES = [
  'OPEN',
  'RETURNED',
  'WRITTEN_OFF',
  'TRANSFERRED',
  'CANCELLED',
] as const;
export type CustodyState = (typeof CUSTODY_STATES)[number];

export interface CustodyRow {
  id: string;
  warehouse: string;
  warehouse_code: string;
  holder_name_en: string;
  holder_name_bn: string;
  item: string;
  item_code: string;
  item_name_en: string;
  item_name_bn: string;
  unit_code: string;
  lot_no: string | null;
  oid: string | null;
  qty: string;
  outstanding: string;
  state: CustodyState;
  issued_txn: string;
  issue_number: string;
  received_at: string;
  due_date: string | null;
  closed_at: string | null;
  overdue: boolean;
  waiting_write_offs: { number: string; qty: string; reason: string }[];
}

export interface Clearance {
  employee: string;
  clear: boolean;
  items: CustodyRow[];
}

const BASE = '/api/v1/custody/';

export function useCustody(query: Record<string, string | number | undefined>) {
  return useStockQuery<Page<CustodyRow>>('custody', BASE, query);
}

export function useMyCustody(query: Record<string, string | number | undefined>) {
  return useStockQuery<Page<CustodyRow>>('custody-mine', `${BASE}mine/`, query);
}

export function useClearance(employee: string) {
  return useStockQuery<Clearance>('custody-clearance', `${BASE}clearance/`, { employee });
}

export type CustodyAction = { id: string; key: string } & (
  | { step: 'transfer'; body: { employee: string; qty: string } }
  | { step: 'write-off'; body: { reason: string; qty: string } }
);

export function useCustodyAction() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, key, step, body }: CustodyAction) =>
      apiFetch<unknown>(`${BASE}${id}/${step}/`, { method: 'POST', body, idempotencyKey: key }),
    onSuccess: () => client.invalidateQueries(),
  });
}
