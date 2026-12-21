import type { TransferState } from '@/api/transfers';

export const STATE_COLORS: Record<TransferState, string> = {
  DRAFT: 'default',
  APPROVED: 'processing',
  DISPATCHED: 'processing',
  PARTIALLY_RECEIVED: 'warning',
  RECEIVED: 'success',
  CLOSED: 'success',
  CANCELLED: 'default',
};

export const hasQty = (value: string) => /[1-9]/.test(value);

/** Whole days since it left. */
export const ageDays = (since: string, now: number = Date.now()): number =>
  Math.max(0, Math.floor((now - new Date(since).getTime()) / 86_400_000));
