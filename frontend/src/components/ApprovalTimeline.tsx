import { Alert, App as AntApp, Button, Collapse, Space, Tag, Timeline } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useApprovalActions, useDocumentApprovals } from '@/api/approvals';
import type { Approval, ApprovalStatus, DocumentTypeCode } from '@/api/approvals';
import { errorText, ApiError } from '@/api/errors';
import { useIdempotencyKey } from '@/api/idempotency';
import { useCan } from '@/auth/useCan';
import { localizeDigits } from '@/i18n/digits';
import { ApprovalActions } from './ApprovalActions';
import { formatDateTime } from './datetime';
import { ErrorState, LoadingState } from './states';

export const STATUS_COLORS: Record<ApprovalStatus, string> = {
  PENDING: 'warning',
  APPROVED: 'success',
  REJECTED: 'error',
  RETURNED: 'warning',
  CANCELLED: 'default',
};

interface Props {
  documentType: DocumentTypeCode;
  documentId: string;
  warehouse: string;
  /** The document's version and whether it is still a draft: approval is asked for a draft as it is now. */
  version: number;
  isDraft: boolean;
  /** Who may ask for approval. */
  submitPermission: string;
}

/** The "Approvals" card of a document: who was asked, who answered, who is next (theme.html#requisition).
 * Shows nothing when the document needs no approval and never had one. */
export function ApprovalTimeline(props: Props) {
  const { documentType, documentId, warehouse, version, isDraft, submitPermission } = props;
  const { t, i18n } = useTranslation('workflow');
  const can = useCan();
  const { message } = AntApp.useApp();
  const { submit } = useApprovalActions();
  const idempotency = useIdempotencyKey();
  const [failure, setFailure] = useState<string>();
  const found = useDocumentApprovals(documentType, documentId, warehouse);

  if (found.isLoading) return <LoadingState />;
  // a store the reader does not work with: there is nothing here for them
  if (found.error instanceof ApiError && found.error.status === 404) return null;
  if (found.isError || !found.data)
    return (
      <div className="card">
        <ErrorState title={t('loadError')} onRetry={() => void found.refetch()} />
      </div>
    );
  const { needs_approval: needed, results } = found.data;
  const current = results.some(
    (a) => a.document_version === version && ['PENDING', 'APPROVED'].includes(a.status),
  );
  const canAsk = isDraft && needed && !current && can(submitPermission, warehouse);
  if (results.length === 0 && !(isDraft && needed)) return null;
  const [latest, ...earlier] = results;

  const ask = () => {
    setFailure(undefined);
    submit.mutate(
      { document_type: documentType, document_id: documentId, key: idempotency.key() },
      {
        onSuccess: () => {
          idempotency.renew();
          void message.success(t('done.SUBMIT'));
        },
        onError: (error) => {
          idempotency.renew();
          setFailure(errorText(error));
        },
      },
    );
  };

  return (
    <section className="card stack" aria-label={t('title')}>
      <h3>{t('title')}</h3>
      {failure && <Alert type="error" showIcon title={failure} />}
      {latest ? <Round approval={latest} /> : <div className="muted">{t('notAsked')}</div>}
      {latest?.status === 'PENDING' && latest.mine && <ApprovalActions approval={latest} />}
      {canAsk && (
        <div className="no-print">
          <Button loading={submit.isPending} onClick={ask}>
            {t('ask')}
          </Button>
        </div>
      )}
      {earlier.length > 0 && (
        <Collapse
          size="small"
          items={[
            {
              key: 'earlier',
              label: t('earlier', { count: localizeDigits(earlier.length, i18n.language) }),
              children: earlier.map((a) => <Round key={a.id} approval={a} />),
            },
          ]}
        />
      )}
    </section>
  );
}

/** One round of approval: submitted, then each step with what happened to it. */
function Round({ approval }: { approval: Approval }) {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const at = (value: string) => formatDateTime(value, lang);
  const n = (value: number) => localizeDigits(value, lang);

  const steps = approval.steps.map((step, index) => {
    const answers = approval.actions.filter((a) => a.step === index);
    const approvedBy = new Set(answers.filter((a) => a.action === 'APPROVE').map((a) => a.actor));
    const refused = answers.some((a) => a.action === 'REJECT' || a.action === 'RETURN');
    const passed =
      approval.status === 'APPROVED'
        ? index <= approval.current_step
        : index < approval.current_step;
    const now = approval.status === 'PENDING' && index === approval.current_step;
    const waiting = step.approvers.filter((p) => !approvedBy.has(p.id));
    return {
      key: `step-${step.order}`,
      color: passed ? 'green' : refused ? 'red' : now ? 'blue' : 'gray',
      content: (
        <div>
          <b>{t('step', { number: n(step.order) })}</b>{' '}
          {passed && <Tag color="success">{t('status.APPROVED')}</Tag>}
          {!passed && !refused && (
            <Tag color={now ? 'warning' : 'default'}>
              {t(`mode.${step.mode}`, {
                needed: n(step.needed),
                count: n(step.approvers.length),
              })}
            </Tag>
          )}
          {answers.map((a) => (
            <div key={a.id} className="muted">
              {t(`did.${a.action}`, { name: a.actor_name, other: a.delegated_to_name ?? '' })} ·{' '}
              {at(a.at)}
              {a.comment && <div>“{a.comment}”</div>}
            </div>
          ))}
          {!passed && !refused && (
            <div className="muted">
              {now && `${t('waitingFor')} `}
              {waiting.map((p) => p.name).join(', ')}
            </div>
          )}
        </div>
      ),
    };
  });

  return (
    <div>
      <Space wrap style={{ marginBottom: 12 }}>
        <Tag color={STATUS_COLORS[approval.status]}>{t(`status.${approval.status}`)}</Tag>
        {approval.workflow_name && (
          <span className="muted">
            {(lang === 'bn' && approval.workflow_name.bn) || approval.workflow_name.en}
          </span>
        )}
      </Space>
      <Timeline
        items={[
          {
            key: 'submitted',
            color: 'green',
            content: (
              <div>
                <b>{t('submitted')}</b>
                <div className="muted">
                  {approval.requester_name ?? '—'} · {at(approval.created_at)}
                </div>
              </div>
            ),
          },
          ...steps,
        ]}
      />
    </div>
  );
}
