import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useActiveOrganizationId } from './organization';

// The stock read APIs and the reversal (docs/API.md, sub-phases 5.4 and 5.5). Quantities and money are decimal
// strings; a value the signed-in person may not see is null.

export const TXN_TYPES = [
  'OPENING',
  'RECEIPT',
  'ISSUE',
  'RETURN',
  'TRANSFER_DISPATCH',
  'TRANSFER_RECEIVE',
  'STATUS_CHANGE',
  'POOL_MOVE',
  'ADJUSTMENT',
  'AUDIT_ADJUSTMENT',
  'DISPOSAL',
  'REVERSAL',
] as const;
export type TxnType = (typeof TXN_TYPES)[number];

export const STATUS_CODES = [
  'AVAILABLE',
  'IN_TRANSIT',
  'DAMAGED',
  'QUARANTINED',
  'RETURNED',
  'EXPIRED',
  'LOST',
  'DISPOSED',
  'SCRAP_PENDING',
  'QUALITY_INSPECTION',
] as const;

/** The six stock states, in the order they are shown (CR-102). */
export const STOCK_STATES = [
  'unrestricted',
  'reserved',
  'quality_inspection',
  'blocked',
  'returns',
  'in_transfer',
] as const;
export type StockStates = Record<(typeof STOCK_STATES)[number], string>;

interface ItemNames {
  item: string;
  item_code: string;
  item_name_en: string;
  item_name_bn: string;
}

export interface StockRow extends ItemNames {
  tracking_mode: 'BULK' | 'LOT' | 'SERIALIZED';
  uom_code: string;
  warehouse: string;
  warehouse_code: string;
  location: string;
  location_code: string;
  lot: string | null;
  lot_no: string | null;
  expiry_date: string | null;
  status: string;
  status_code: string;
  pool?: string;
  pool_code?: string;
  grade?: string;
  grade_code?: string;
  on_hand: string;
  reserved: string;
  available: string;
  value: string | null;
}

export interface StockTotals {
  on_hand: string;
  reserved: string;
  available: string;
  value: string | null;
  states: StockStates;
}

export interface Movement extends ItemNames {
  id: string;
  txn: string;
  number: string;
  txn_type: TxnType;
  uom_code: string;
  warehouse_code: string;
  location_code: string;
  status_code: string;
  pool_code?: string;
  grade_code?: string;
  lot_no: string | null;
  unit: string | null;
  oid: string | null;
  qty_delta: string;
  unit_cost: string | null;
  value_delta: string | null;
  posted_at: string;
  posted_by_name: string | null;
}

export interface Transaction {
  id: string;
  number: string;
  txn_type: TxnType;
  state: 'DRAFT' | 'POSTED' | 'REVERSED' | 'CANCELLED';
  warehouse: string;
  warehouse_code: string;
  counterparty_name_en: string | null;
  counterparty_name_bn: string | null;
  reason_code: string;
  remarks: string;
  source_doc_type: string;
  reverses: string | null;
  reverses_number: string | null;
  reversed_by: string | null;
  reversed_by_number: string | null;
  posted_at: string;
  posted_by_name: string | null;
  total_value: string | null;
}

export interface TransactionLine extends ItemNames {
  id: string;
  line_no: number;
  qty: string;
  uom_code: string;
  lot_no: string | null;
  unit: string | null;
  oid: string | null;
  from_location_code: string | null;
  to_location_code: string | null;
  from_status_code: string | null;
  pool_code?: string;
  grade_code?: string;
  to_pool_code?: string | null;
  to_grade_code?: string | null;
  to_status_code: string | null;
  cascaded: boolean;
}

export interface TransactionDetail extends Transaction {
  lines: TransactionLine[];
  movements: Movement[];
}

export interface BinCardLine {
  txn: string;
  number: string;
  txn_type: TxnType;
  posted_at: string;
  qty_in: string;
  qty_out: string;
  balance: string;
}

export interface BinCard {
  count: number;
  results: BinCardLine[];
  uom_code: string;
  opening_balance: string;
  closing_balance: string;
}

export interface Lot extends ItemNames {
  id: string;
  lot_no: string;
  mfg_date: string | null;
  expiry_date: string | null;
}

export interface Unit extends ItemNames {
  id: string;
  oid: string;
  lot_no: string | null;
  serial_no: string;
  parent_unit: string | null;
  parent_oid: string | null;
  status_code: string;
  warehouse_code: string;
  location_code: string | null;
  in_stock: boolean;
  last_detected_at: string | null;
  last_detection_source: string;
  acquired_cost: string | null;
}

export interface UnitMovement {
  id: string;
  txn: string;
  number: string;
  txn_type: TxnType;
  warehouse_code: string;
  location_code: string;
  status_code: string;
  qty_delta: string;
  posted_at: string;
}

export interface Identifier {
  id: string;
  technology: string;
  value: string;
  is_internal: boolean;
  is_active: boolean;
}

type Query = Record<string, string | number | string[] | undefined>;

/** One read of the active organization. `key` names the resource, so a reversal can refresh all of them. */
export function useStockQuery<T>(key: string, path: string, query: Query = {}, enabled = true) {
  const org = useActiveOrganizationId();
  const clean = Object.fromEntries(
    Object.entries(query).filter(([, v]) => v !== undefined && v !== ''),
  );
  return useQuery({
    queryKey: [key, org, path, clean],
    queryFn: ({ signal }) => apiFetch<T>(path, { query: clean, signal }),
    enabled,
    meta: { silent: true }, // the page shows its own error state with a retry button
  });
}

export function useReverseTransaction(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ reason, key }: { reason: string; key: string }) =>
      apiFetch<TransactionDetail & { warnings: string[] }>(`/api/v1/transactions/${id}/reverse/`, {
        method: 'POST',
        body: { reason },
        idempotencyKey: key,
      }),
    // the stock, the ledger, the units and the bin cards all changed
    onSuccess: () => client.invalidateQueries(),
  });
}
