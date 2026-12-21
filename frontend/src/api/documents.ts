import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useStockQuery } from './inventory';
import type { Page } from './paged';

// The stock documents (docs/API.md, sub-phases 6.2 to 6.4). Quantities and money are decimal strings.

export type DocKind =
  'stock-in' | 'stock-out' | 'returns' | 'adjustments' | 'status-changes' | 'pool-moves';

export interface DocumentRow {
  id: string;
  state: 'DRAFT' | 'POSTED' | 'CANCELLED';
  number: string;
  warehouse: string;
  warehouse_code: string;
  supplier: string | null;
  supplier_name_en: string | null;
  supplier_name_bn: string | null;
  counterparty: string | null;
  counterparty_name_en: string | null;
  counterparty_name_bn: string | null;
  reason_code: string;
  reference_no: string;
  purpose: string;
  remarks: string;
  transaction: string | null;
  reversed: boolean;
  total_value: string | null;
  version: number;
  created_at: string;
  created_by_name: string | null;
  posted_at: string | null;
}

export interface DocumentLine {
  id: string;
  line_no: number;
  item: string;
  item_code: string;
  item_name_en: string;
  item_name_bn: string;
  tracking_mode: 'BULK' | 'LOT' | 'SERIALIZED';
  qty: string;
  uom: string;
  uom_code: string;
  location: string | null;
  location_code: string | null;
  status: string | null;
  status_code: string | null;
  to_status: string | null;
  to_status_code: string | null;
  direction: 'IN' | 'OUT' | 'MOVE';
  pool?: string;
  pool_code?: string;
  grade?: string;
  grade_code?: string;
  to_pool?: string | null;
  to_pool_code?: string | null;
  to_grade?: string | null;
  to_grade_code?: string | null;
  lot: string | null;
  lot_no: string;
  lot_number: string;
  mfg_date: string | null;
  expiry_date: string | null;
  unit: string | null;
  identification_method?: 'MANUAL' | 'SCAN' | 'CAMERA';
  scanned_values?: string[];
  oid: string | null;
  serial_no: string;
  unit_cost: string | null;
  available: string | null;
  /** Of a posted return: what still waits for inspection, in the base unit. */
  waiting: string | null;
  remarks: string;
}

export interface DocumentDetail extends DocumentRow {
  lines: DocumentLine[];
  warnings: string[];
}

/** Text values, plus how a scanned line was entered. */
export type LineBody = Record<string, string | string[]>;

export interface DocumentBody {
  warehouse?: string;
  supplier?: string | null;
  counterparty?: string | null;
  reason_code?: string;
  reference_no?: string;
  purpose?: string;
  remarks?: string;
  lines: LineBody[];
}

export interface Status {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
  available_for_issue: boolean;
}

export interface Reason {
  code: string;
  name_en: string;
  name_bn: string;
  direction: 'INCREASE' | 'DECREASE' | 'EITHER';
}

export interface Measure {
  capacity: string;
  used: string | null;
  uom_code: string;
}

export interface LocationUsage {
  location: string;
  qty: Measure | null;
  weight: Measure | null;
  volume: Measure | null;
}

export const useDocuments = (kind: DocKind, query: Record<string, string | number | undefined>) =>
  useStockQuery<Page<DocumentRow>>('documents', `/api/v1/${kind}/`, query);

export const useDocument = (kind: DocKind, id: string | undefined) =>
  useStockQuery<DocumentDetail>('documents', `/api/v1/${kind}/${id}/`, {}, Boolean(id));

export const useStatuses = () =>
  useStockQuery<Status[]>('inventory-statuses', '/api/v1/inventory-statuses/');

export const useReasons = () =>
  useStockQuery<Reason[]>('adjustment-reasons', '/api/v1/adjustment-reasons/');

export const useLocationUsage = (warehouse: string, enabled = true) =>
  useStockQuery<LocationUsage[]>(
    'location-usage',
    '/api/v1/location-usage/',
    { warehouse },
    enabled,
  );

const ifMatch = (version: number) => `"${version}"`;

export function useDocumentActions(kind: DocKind) {
  const client = useQueryClient();
  const base = `/api/v1/${kind}/`;
  // a posting changes the stock, the ledger, the lots and the units too
  const done = () => void client.invalidateQueries();
  return {
    create: useMutation({
      mutationFn: ({ body, key }: { body: DocumentBody; key: string }) =>
        apiFetch<DocumentDetail>(base, { method: 'POST', body, idempotencyKey: key }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: (v: { id: string; version: number; body: DocumentBody; key: string }) =>
        apiFetch<DocumentDetail>(`${base}${v.id}/`, {
          method: 'PATCH',
          body: v.body,
          ifMatch: ifMatch(v.version),
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
    post: useMutation({
      mutationFn: (v: { id: string; version: number; key: string }) =>
        apiFetch<DocumentDetail>(`${base}${v.id}/post/`, {
          method: 'POST',
          body: {},
          ifMatch: ifMatch(v.version),
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
    cancel: useMutation({
      mutationFn: (v: { id: string; version: number; key: string }) =>
        apiFetch<DocumentDetail>(`${base}${v.id}/`, {
          method: 'DELETE',
          ifMatch: ifMatch(v.version),
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
    inspect: useMutation({
      mutationFn: (v: { id: string; lines: LineBody[]; key: string }) =>
        apiFetch<DocumentDetail>(`${base}${v.id}/inspect/`, {
          method: 'POST',
          body: { lines: v.lines },
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
  };
}
