import type { DocKind } from '@/api/documents';

/** What differs between the document screens. The API enforces all of it again. */
export interface KindConfig {
  kind: DocKind;
  permission: string;
  supplier?: boolean;
  party: 'none' | 'optional' | 'required';
  reason?: boolean;
  reference?: boolean;
  purpose?: boolean;
}

export const KINDS: Record<DocKind, KindConfig> = {
  'stock-in': {
    kind: 'stock-in',
    permission: 'inventory.stock_in.post',
    supplier: true,
    party: 'optional',
    reference: true,
  },
  'stock-out': {
    kind: 'stock-out',
    permission: 'inventory.stock_out.post',
    party: 'required',
    reference: true,
    purpose: true,
  },
  returns: {
    kind: 'returns',
    permission: 'inventory.return.post',
    party: 'required',
    reference: true,
  },
  adjustments: {
    kind: 'adjustments',
    permission: 'inventory.adjustment.post',
    party: 'none',
    reason: true,
  },
  'status-changes': {
    kind: 'status-changes',
    permission: 'inventory.status.change',
    party: 'none',
    reason: true,
  },
  'pool-moves': {
    kind: 'pool-moves',
    permission: 'inventory.pool.move',
    party: 'none',
  },
};
