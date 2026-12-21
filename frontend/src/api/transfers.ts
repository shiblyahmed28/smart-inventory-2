import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useStockQuery } from './inventory';
import type { Page } from './paged';

// Inter-warehouse transfers (docs/API.md, sub-phases 6.5 and 6.6). Quantities are decimal strings.

export const TRANSFER_STATES = [
  'DRAFT',
  'APPROVED',
  'DISPATCHED',
  'PARTIALLY_RECEIVED',
  'RECEIVED',
  'CLOSED',
  'CANCELLED',
] as const;
export type TransferState = (typeof TRANSFER_STATES)[number];

export interface TransferRow {
  id: string;
  number: string;
  state: TransferState;
  source_warehouse: string;
  source_warehouse_code: string;
  destination_warehouse: string;
  destination_warehouse_code: string;
  reference_no: string;
  remarks: string;
  version: number;
  created_at: string;
  created_by_name: string | null;
  approved_at: string | null;
  approved_by_name: string | null;
  dispatched_at: string | null;
}

export interface TransferLine {
  id: string;
  line_no: number;
  item: string;
  item_code: string;
  item_name_en: string;
  item_name_bn: string;
  qty: string;
  uom: string;
  uom_code: string;
  base_qty: string;
  from_location: string;
  pool?: string;
  grade?: string;
  pool_code?: string;
  grade_code?: string;
  from_location_code: string;
  lot: string | null;
  lot_number: string;
  unit: string | null;
  identification_method?: 'MANUAL' | 'SCAN' | 'CAMERA';
  scanned_values?: string[];
  oid: string | null;
  dispatched: string;
  received: string;
  returned: string;
  written_off: string;
  outstanding: string;
}

export interface TransferEvent {
  transaction: string;
  number: string;
  kind: 'DISPATCH' | 'RECEIVE' | 'RETURN' | 'WRITE_OFF';
  state: 'POSTED' | 'REVERSED';
  posted_at: string;
}

export interface TransferDetail extends TransferRow {
  lines: TransferLine[];
  history: TransferEvent[];
  warnings: string[];
}

export interface Destination {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
}

export interface InTransitRow {
  transfer: string;
  number: string;
  source_warehouse_code: string;
  destination_warehouse_code: string;
  dispatched_at: string;
  item: string;
  item_code: string;
  item_name_en: string;
  item_name_bn: string;
  qty: string;
  uom_code: string;
}

export interface TransferBody {
  source_warehouse?: string;
  destination_warehouse?: string;
  reference_no: string;
  remarks: string;
  lines: Record<string, string | string[]>[];
}

const BASE = '/api/v1/stock-transfers/';

export const useTransfers = (query: Record<string, string | number | undefined>) =>
  useStockQuery<Page<TransferRow>>('transfers', BASE, query);

export const useTransfer = (id: string | undefined) =>
  useStockQuery<TransferDetail>('transfers', `${BASE}${id}/`, {}, Boolean(id));

export const useDestinations = () =>
  useStockQuery<Destination[]>('transfer-destinations', `${BASE}destinations/`);

export const useInTransit = () => useStockQuery<InTransitRow[]>('in-transit', `${BASE}in-transit/`);

export type TransferStep = 'approve' | 'cancel' | 'dispatch' | 'receive' | 'resolve-discrepancy';

export function useTransferActions() {
  const client = useQueryClient();
  // a step changes the stock, the ledger and what is on the road
  const done = () => void client.invalidateQueries();
  return {
    create: useMutation({
      mutationFn: ({ body, key }: { body: TransferBody; key: string }) =>
        apiFetch<TransferDetail>(BASE, { method: 'POST', body, idempotencyKey: key }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: (v: { id: string; version: number; body: TransferBody; key: string }) =>
        apiFetch<TransferDetail>(`${BASE}${v.id}/`, {
          method: 'PATCH',
          body: v.body,
          ifMatch: `"${v.version}"`,
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
    step: useMutation({
      mutationFn: (v: { id: string; step: TransferStep; body?: object; key: string }) =>
        apiFetch<TransferDetail>(`${BASE}${v.id}/${v.step}/`, {
          method: 'POST',
          body: v.body ?? {},
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
  };
}
