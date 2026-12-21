import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useStockQuery } from './inventory';
import type { Page } from './paged';

// The approval engine (docs/API.md "Approvals", sub-phases 9.1 and 9.2).

export type DocumentTypeCode = 'adjustment' | 'custody_writeoff' | 'requisition' | 'transfer';
export const DOCUMENT_TYPES: DocumentTypeCode[] = [
  'adjustment',
  'custody_writeoff',
  'requisition',
  'transfer',
];
/** Who may answer an approval of each kind (the API checks again, per warehouse). */
export const APPROVE_PERMISSIONS = [
  'inventory.adjustment.post',
  'inventory.transfer.approve',
  'workflow.requisition.approve',
];

export type ApprovalStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'RETURNED' | 'CANCELLED';
export type ActionKind = 'APPROVE' | 'REJECT' | 'RETURN' | 'DELEGATE';
export type StepMode = 'ANY_ONE' | 'ALL_REQUIRED' | 'MIN_N_OF_M';

export interface Person {
  id: string;
  name: string;
}

export interface ApprovalStepPeople {
  order: number;
  mode: StepMode;
  needed: number;
  approvers: Person[];
}

export interface ApprovalRow {
  id: string;
  document_type: DocumentTypeCode;
  document_id: string;
  document_number: string;
  document_version: number;
  warehouse: string | null;
  warehouse_code: string | null;
  requester: string | null;
  requester_name: string | null;
  status: ApprovalStatus;
  current_step: number;
  step_count: number;
  created_at: string;
  link: string;
}

export interface ApprovalActionRow {
  id: string;
  step: number;
  actor: string;
  actor_name: string;
  action: ActionKind;
  comment: string;
  delegated_to_name: string | null;
  at: string;
}

export interface Approval extends ApprovalRow {
  steps: ApprovalStepPeople[];
  waiting_on: string[];
  mine: boolean;
  actions: ApprovalActionRow[];
  workflow_name: { en: string; bn: string } | null;
}

export interface ChainStep {
  order?: number;
  mode: StepMode;
  min_approvals: number;
  org_unit_head: boolean;
  permission_holders: boolean;
  roles: string[];
  users: string[];
  resolver?: string;
  optional?: boolean;
  min_amount?: string | null;
  min_qty_factor?: string | null;
}

export interface Resolver {
  code: string;
  name_en: string;
  name_bn: string;
}

export interface Conditions {
  min_value?: string;
  warehouse_ids?: string[];
  category_ids?: string[];
  org_unit_ids?: string[];
}

export interface Chain {
  id: string;
  document_type: DocumentTypeCode;
  name_en: string;
  name_bn: string;
  priority: number;
  conditions: Conditions;
  is_active: boolean;
  version: number;
  steps: ChainStep[];
}

export type ChainBody = Omit<Chain, 'id' | 'is_active' | 'version'>;

export interface PreviewBody {
  document_type: DocumentTypeCode;
  warehouse: string;
  requester?: string | null;
  value?: string | null;
  category_ids?: string[];
  qty_ratio?: string | null;
}

export interface Preview {
  workflow: Chain | null;
  auto_approved: boolean;
  steps: ApprovalStepPeople[];
}

const BASE = '/api/v1/approvals/';
const CHAINS = '/api/v1/approval-workflows/';

export const useInbox = (query: Record<string, string | number | undefined>) =>
  useStockQuery<Page<ApprovalRow>>('approvals', `${BASE}inbox/`, query);

/** Ways of choosing approvers that an app or an edition added; none in the plain product. */
export const useResolvers = () => useStockQuery<Resolver[]>('approvals', `${CHAINS}resolvers/`, {});

export const useApproval = (id: string | undefined) =>
  useStockQuery<Approval>('approvals', `${BASE}${id}/`, {}, Boolean(id));

export const useDocumentApprovals = (
  documentType: DocumentTypeCode,
  documentId: string,
  warehouse: string,
) =>
  useStockQuery<{ needs_approval: boolean; results: Approval[] }>('approvals', `${BASE}document/`, {
    document_type: documentType,
    document_id: documentId,
    warehouse,
  });

/** Who the reader may hand a waiting approval to; empty while delegation is off. */
export const useDelegates = (id: string) =>
  useStockQuery<{ results: Person[] }>('approvals', `${BASE}${id}/delegates/`);

export function useApprovalActions() {
  const client = useQueryClient();
  // the last approval posts, reserves or cancels: the document and the stock change with it
  const done = () => void client.invalidateQueries();
  return {
    submit: useMutation({
      mutationFn: (v: { document_type: DocumentTypeCode; document_id: string; key: string }) =>
        apiFetch<Approval>(BASE, {
          method: 'POST',
          body: { document_type: v.document_type, document_id: v.document_id },
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
    act: useMutation({
      mutationFn: (v: {
        id: string;
        action: ActionKind;
        comment: string;
        delegateTo?: string;
        key: string;
      }) =>
        apiFetch<Approval>(`${BASE}${v.id}/act/`, {
          method: 'POST',
          body: { action: v.action, comment: v.comment, delegate_to: v.delegateTo },
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
  };
}

export function useChainActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: ['approval-workflows'] });
  return {
    create: useMutation({
      mutationFn: ({ body, key }: { body: ChainBody; key: string }) =>
        apiFetch<Chain>(CHAINS, { method: 'POST', body, idempotencyKey: key }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: (v: { id: string; version: number; body: ChainBody; key: string }) =>
        apiFetch<Chain>(`${CHAINS}${v.id}/`, {
          method: 'PATCH',
          body: v.body,
          ifMatch: `"${v.version}"`,
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
    setActive: useMutation({
      mutationFn: (v: { id: string; active: boolean; key: string }) =>
        apiFetch<Chain>(v.active ? `${CHAINS}${v.id}/reactivate/` : `${CHAINS}${v.id}/`, {
          method: v.active ? 'POST' : 'DELETE',
          idempotencyKey: v.key,
        }),
      onSuccess: done,
    }),
    preview: useMutation({
      mutationFn: (body: PreviewBody) =>
        apiFetch<Preview>(`${CHAINS}preview/`, { method: 'POST', body }),
    }),
  };
}
