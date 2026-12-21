import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiBlob, apiFetch } from './client';
import { useStockQuery } from './inventory';
import type { Page } from './paged';

// Requisitions and their fulfilment (docs/API.md, sub-phases 9.3 to 9.5). Quantities are decimal strings.

export const REQUISITION_STATES = [
  'DRAFT',
  'PENDING_APPROVAL',
  'APPROVED',
  'PARTIALLY_ISSUED',
  'COMPLETED',
  'REJECTED',
  'CANCELLED',
  'EXPIRED',
] as const;
export type RequisitionState = (typeof REQUISITION_STATES)[number];
export const PRIORITIES = ['NORMAL', 'HIGH', 'URGENT'] as const;
export type Priority = (typeof PRIORITIES)[number];
export const OPEN_STATES: RequisitionState[] = ['APPROVED', 'PARTIALLY_ISSUED'];

export interface RequisitionRow {
  id: string;
  number: string;
  state: RequisitionState;
  priority: Priority;
  required_by: string | null;
  purpose: string;
  remarks: string;
  warehouse: string;
  warehouse_code: string;
  requester: string;
  requester_name: string;
  org_unit_name_en: string | null;
  org_unit_name_bn: string | null;
  submitted_at: string | null;
  decision_comment: string;
  version: number;
  created_at: string;
}

export interface EntitlementHit {
  rule: string;
  mode: 'WARN' | 'BLOCK' | 'EXTRA_APPROVAL';
  period: 'DAY' | 'MONTH' | 'QUARTER' | 'YEAR';
  allowed: string;
  used: string;
  asked: string;
  over: boolean;
}

export interface RequisitionLine {
  id: string;
  line_no: number;
  item: string;
  item_code: string;
  item_name_en: string;
  item_name_bn: string;
  uom: string;
  uom_code: string;
  qty: string;
  base_qty: string;
  base_uom_code: string;
  approved_base_qty: string;
  issued_base_qty: string;
  purpose: string;
  entitlement: EntitlementHit[];
  available: string;
}

export interface Hold {
  item: string;
  location: string;
  location_code: string;
  lot: string | null;
  lot_no: string | null;
  unit: string | null;
  unit_oid: string | null;
  /** CR-101 */
  pool?: string;
  pool_code?: string;
  grade?: string;
  grade_code?: string;
  qty: string;
}

export interface IssueRow {
  id: string;
  transaction: string;
  number: string;
  issued_by_name: string;
  issued_at: string;
  confirmed_at: string | null;
  method: '' | 'CODE' | 'REQUESTER' | 'ATTACHMENT';
  reversed_at: string | null;
}

export interface Slot {
  id: string;
  warehouse: string;
  warehouse_code: string;
  starts_at: string;
  ends_at: string;
  capacity: number;
  taken: number | null;
  note: string;
}

export interface RequisitionDetail extends RequisitionRow {
  lines: RequisitionLine[];
  holds: Hold[];
  issues: IssueRow[];
  slot: Slot | null;
  expires_at: string | null;
  may_adjust: boolean;
}

export interface Store {
  id: string;
  code: string;
  name_en: string;
  name_bn: string;
}

export interface LineInput {
  item: string;
  qty: string;
  uom?: string;
  purpose?: string;
}

export interface RequisitionInput {
  warehouse: string;
  priority: Priority;
  required_by: string | null;
  purpose: string;
  lines: LineInput[];
}

export interface Pick {
  line: string;
  location: string;
  qty: string;
  lot: string | null;
  unit: string | null;
  pool?: string;
  grade?: string;
  identification_method?: 'MANUAL' | 'SCAN' | 'CAMERA';
  scanned_values?: string[];
}

export type RequisitionStep =
  | { step: 'submit' | 'cancel'; version: number }
  | { step: 'reserve' | 'handover-code' }
  | { step: 'slot'; body: { slot: string } }
  | { step: 'handover'; body: { code?: string; attachment?: string } }
  | { step: 'issue'; body: { picks: Pick[] } }
  | { step: 'quantities'; body: { lines: { line: string; qty: string }[] } };

const BASE = '/api/v1/requisitions/';

export function useRequisitions(query: Record<string, string | number | undefined>) {
  return useStockQuery<Page<RequisitionRow>>('requisitions', BASE, query);
}

export function useRequisition(id: string | undefined) {
  return useStockQuery<RequisitionDetail>('requisitions', `${BASE}${id}/`, {}, Boolean(id));
}

export function useStores() {
  return useStockQuery<Store[]>('requisition-stores', `${BASE}stores/`);
}

export function useSlots(warehouse: string | undefined) {
  return useStockQuery<Page<Slot>>(
    'collection-slots',
    '/api/v1/collection-slots/',
    { warehouse, page_size: 100 },
    Boolean(warehouse),
  );
}

function useRefresh() {
  const client = useQueryClient();
  return () => client.invalidateQueries();
}

export function useRequisitionActions() {
  const refresh = useRefresh();
  const save = useMutation({
    mutationFn: ({
      id,
      version,
      body,
      key,
    }: {
      id?: string;
      version?: number;
      body: RequisitionInput;
      key: string;
    }) =>
      apiFetch<RequisitionDetail>(id ? `${BASE}${id}/` : BASE, {
        method: id ? 'PATCH' : 'POST',
        body,
        idempotencyKey: key,
        ifMatch: id ? `"${version}"` : undefined,
      }),
    onSuccess: refresh,
  });
  const run = useMutation({
    mutationFn: ({ id, key, ...action }: RequisitionStep & { id: string; key: string }) =>
      apiFetch<unknown>(`${BASE}${id}/${action.step}/`, {
        method: 'POST',
        body: 'body' in action ? action.body : {},
        idempotencyKey: key,
        ifMatch: 'version' in action ? `"${action.version}"` : undefined,
      }),
    onSuccess: refresh,
  });
  const addSlot = useMutation({
    mutationFn: ({
      key,
      ...body
    }: {
      warehouse: string;
      starts_at: string;
      ends_at: string;
      capacity: number;
      key: string;
    }) =>
      apiFetch<Slot>('/api/v1/collection-slots/', { method: 'POST', body, idempotencyKey: key }),
    onSuccess: refresh,
  });
  const removeSlot = useMutation({
    mutationFn: ({ id, key }: { id: string; key: string }) =>
      apiFetch<Slot>(`/api/v1/collection-slots/${id}/`, { method: 'DELETE', idempotencyKey: key }),
    onSuccess: refresh,
  });
  return { save, run, addSlot, removeSlot };
}

/** The bilingual Requisition & Issue Note as a PDF. */
export const requisitionNote = (id: string) => apiBlob(`${BASE}${id}/note/`);
