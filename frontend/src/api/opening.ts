import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';

// Opening stock (docs/API.md, sub-phase 6.1). Quantities and costs are decimal strings.

export interface OpeningLineBody {
  item: string;
  location: string;
  qty: string;
  uom?: string;
  unit_cost?: string;
  lot_no?: string;
  mfg_date?: string;
  expiry_date?: string;
  serial_no?: string;
}

export interface OpeningBody {
  warehouse: string;
  remarks: string;
  lines: OpeningLineBody[];
}

export function usePostOpening() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ body, key }: { body: OpeningBody; key: string }) =>
      apiFetch<{ id: string; number: string; warnings: string[] }>('/api/v1/opening-stock/', {
        method: 'POST',
        body,
        idempotencyKey: key,
      }),
    // the stock, the ledger, the lots and the checklist all changed
    onSuccess: () => client.invalidateQueries(),
  });
}
