import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { newIdempotencyKey } from './idempotency';
import type { Page } from './paged';

// Mass stock in and out sessions (docs/API.md, sub-phase 7.4).

export type Direction = 'IN' | 'OUT';
export type ScanResult = 'VALID' | 'ALREADY_ISSUED' | 'NOT_FOUND' | 'OUT_OF_SCOPE';

export interface ScanRow {
  id: string;
  row_no: number;
  value: string;
  method: string;
  result: ScanResult;
  reason: string;
  note: string;
  item: string | null;
  item_code: string;
  item_name_en: string;
  item_name_bn: string;
  oid: string;
  location: string | null;
  location_code: string;
  lot_no: string;
  serial_no: string;
  qty: string | null;
  unit_cost: string | null;
}

export interface Session {
  id: string;
  number: string;
  direction: Direction;
  state: 'OPEN' | 'POSTED' | 'DISCARDED';
  warehouse: string;
  warehouse_code: string;
  supplier: string | null;
  counterparty: string | null;
  expires_at: string;
  document_id: string | null;
  document_number: string;
}

export interface SessionDetail extends Session {
  lines: ScanRow[];
}

export interface ScanAnswer {
  line: string;
  duplicate: boolean;
  session: SessionDetail;
}

/** Only the fields that are filled in are sent: a blank one means "as on the first row". */
export interface RowFields {
  item?: string | null;
  location?: string | null;
  lot_no?: string;
  serial_no?: string;
  qty?: string | null;
  unit_cost?: string | null;
}

const base = (direction: Direction) => `/api/v1/mass-stock-${direction === 'IN' ? 'in' : 'out'}/`;

export const useOpenSessions = (direction: Direction) =>
  useQuery({
    queryKey: ['scan-sessions', direction],
    queryFn: () => apiFetch<Page<Session>>(base(direction), { query: { state: 'OPEN' } }),
  });

export const useSession = (direction: Direction, id: string | undefined) =>
  useQuery({
    queryKey: ['scan-session', id],
    queryFn: () => apiFetch<SessionDetail>(`${base(direction)}${id}/`),
    enabled: Boolean(id),
  });

export function useSessionActions(direction: Direction) {
  const client = useQueryClient();
  const keep = (session: SessionDetail) =>
    client.setQueryData(['scan-session', session.id], session);
  const refetch = (id: string) => client.invalidateQueries({ queryKey: ['scan-session', id] });
  const listChanged = () => client.invalidateQueries({ queryKey: ['scan-sessions', direction] });
  const url = (id: string, rest = '') => `${base(direction)}${id}/${rest}`;

  return {
    start: useMutation({
      mutationFn: (body: {
        warehouse: string;
        supplier?: string | null;
        counterparty?: string | null;
      }) =>
        apiFetch<SessionDetail>(base(direction), {
          method: 'POST',
          body,
          idempotencyKey: newIdempotencyKey(),
        }),
      onSuccess: (session) => {
        keep(session);
        void listChanged();
      },
    }),
    change: useMutation({
      mutationFn: (v: { id: string; supplier?: string | null; counterparty?: string | null }) => {
        const { id, ...body } = v;
        return apiFetch<SessionDetail>(url(id), {
          method: 'PATCH',
          body,
          idempotencyKey: newIdempotencyKey(),
        });
      },
      onSuccess: keep,
    }),
    scan: async (
      id: string,
      body: RowFields & { value?: string; method?: string; count?: number },
    ) => {
      const answer = await apiFetch<ScanAnswer>(url(id, 'scans/'), {
        method: 'POST',
        body,
        idempotencyKey: newIdempotencyKey(),
      });
      keep(answer.session);
      return answer;
    },
    changeRow: useMutation({
      mutationFn: (v: { id: string; line: string; body: RowFields }) =>
        apiFetch<SessionDetail>(url(v.id, `lines/${v.line}/`), {
          method: 'PATCH',
          body: v.body,
          idempotencyKey: newIdempotencyKey(),
        }),
      onSuccess: keep,
    }),
    removeRow: useMutation({
      mutationFn: (v: { id: string; line: string }) =>
        apiFetch<SessionDetail>(url(v.id, `lines/${v.line}/`), {
          method: 'DELETE',
          idempotencyKey: newIdempotencyKey(),
        }),
      onSuccess: keep,
    }),
    discard: useMutation({
      mutationFn: (id: string) =>
        apiFetch<void>(url(id), { method: 'DELETE', idempotencyKey: newIdempotencyKey() }),
      onSuccess: () => listChanged(),
    }),
    post: useMutation({
      mutationFn: (v: { id: string; key: string; excludeInvalid: boolean }) =>
        apiFetch<SessionDetail>(url(v.id, 'post/'), {
          method: 'POST',
          body: { exclude_invalid: v.excludeInvalid },
          idempotencyKey: v.key,
        }),
      onSuccess: (session) => {
        keep(session);
        void listChanged();
      },
      // the server may have judged the scans again
      onError: (_, v) => void refetch(v.id),
    }),
  };
}
