import type { RequisitionStep } from '@/api/requisitions';
import type { RequisitionLine, RequisitionState } from '@/api/requisitions';
import { formatQty } from '@/i18n/decimal';

export const STATE_COLORS: Record<RequisitionState, string> = {
  DRAFT: 'default',
  PENDING_APPROVAL: 'warning',
  APPROVED: 'processing',
  PARTIALLY_ISSUED: 'processing',
  COMPLETED: 'success',
  REJECTED: 'error',
  CANCELLED: 'default',
  EXPIRED: 'default',
};

export const amount = (value: string, language: string, unit: string) =>
  `${formatQty(value, language, unit)} ${unit}`;

/** The strongest thing the entitlement rules say about a line. */
export function entitlementOf(
  line: RequisitionLine,
): 'none' | 'within' | 'warn' | 'extra' | 'over' {
  const over = line.entitlement.filter((hit) => hit.over).map((hit) => hit.mode);
  if (over.includes('BLOCK')) return 'over';
  if (over.includes('EXTRA_APPROVAL')) return 'extra';
  if (over.includes('WARN')) return 'warn';
  return line.entitlement.length > 0 ? 'within' : 'none';
}

export const BADGE_COLORS = { within: 'success', warn: 'warning', extra: 'warning', over: 'error' };

/** A code as typed, on a Bangla or a Latin keyboard: ASCII digits only. */
export const typedCode = (value: string) =>
  value.replace(/[০-৯]/g, (d) => String(d.charCodeAt(0) - 0x09e6)).replace(/\D/g, '');

/** Runs one step on the open requisition and says `done`. */
export type Act = (action: RequisitionStep, done: string) => void;
