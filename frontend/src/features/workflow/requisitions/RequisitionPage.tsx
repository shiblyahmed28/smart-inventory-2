import { formatDocNo } from '@/i18n/digits';
import { Alert, App as AntApp, Button, Descriptions, Space, Tag } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router';
import { ApiError } from '@/api/client';
import { errorText } from '@/api/errors';
import { saveBlob } from '@/api/imports';
import { useIdempotencyKey } from '@/api/idempotency';
import { useMe } from '@/api/me';
import {
  OPEN_STATES,
  requisitionNote,
  useRequisition,
  useRequisitionActions,
} from '@/api/requisitions';
import type { RequisitionDetail, RequisitionStep } from '@/api/requisitions';
import { useCan } from '@/auth/useCan';
import { ApprovalTimeline } from '@/components/ApprovalTimeline';
import { AttachmentList } from '@/components/AttachmentList';
import { AuditTrail } from '@/components/AuditTrail';
import { formatDateTime } from '@/components/datetime';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { formatDay } from '../../inventory/common';
import { STATE_COLORS } from './common';
import { RequisitionForm } from './RequisitionForm';
import { Lines } from './RequisitionLines';
import { Collection } from './RequisitionCollection';
import { Issues } from './RequisitionIssues';

/** A new requisition, a draft of one's own, or one on its way. */
export default function RequisitionPage() {
  const { id } = useParams();
  const { t } = useTranslation('workflow');
  const can = useCan();
  const me = useMe();
  const found = useRequisition(id);

  if (!id) {
    return (
      <>
        <PageHead title={t('req.new')} note={t('req.note')} />
        {can('workflow.requisition.create') ? (
          <RequisitionForm />
        ) : (
          <div className="card">
            <EmptyState title={t('req.notAllowed')} />
          </div>
        )}
      </>
    );
  }
  if (found.isLoading) return <LoadingState />;
  if (found.isError || !found.data)
    return found.error instanceof ApiError && found.error.status === 404 ? (
      <ErrorState title={t('req.notFound')} />
    ) : (
      <ErrorState title={t('req.loadError')} onRetry={() => void found.refetch()} />
    );
  return <Detail requisition={found.data} mine={found.data.requester === me.data?.id} />;
}
export { RequisitionPage as Component };

function Detail({ requisition, mine }: { requisition: RequisitionDetail; mine: boolean }) {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const can = useCan();
  const { message } = AntApp.useApp();
  const { run } = useRequisitionActions();
  const idempotency = useIdempotencyKey();
  const [failure, setFailure] = useState<string>();
  const { state } = requisition;
  const open = OPEN_STATES.includes(state);
  const store = can('workflow.requisition.issue', requisition.warehouse);
  const draft = state === 'DRAFT' && mine;
  const unconfirmed = requisition.issues.some((i) => !i.confirmed_at && !i.reversed_at);
  const version = requisition.version;

  const act = (action: RequisitionStep, done: string) => {
    setFailure(undefined);
    run.mutate(
      { ...action, id: requisition.id, key: idempotency.key() },
      {
        onSuccess: () => {
          idempotency.renew();
          void message.success(t(done));
        },
        onError: (error) => {
          idempotency.renew();
          setFailure(errorText(error));
        },
      },
    );
  };

  const print = async () => {
    setFailure(undefined);
    try {
      const file = await requisitionNote(requisition.id);
      if (file) saveBlob(file, `${requisition.number}.pdf`);
    } catch (error) {
      setFailure(errorText(error));
    }
  };

  return (
    <>
      <PageHead
        title={`${formatDocNo(requisition.number)} · ${t(`req.states.${state}`)}`}
        note={requisition.purpose}
        actions={
          <Space wrap className="no-print">
            <Button onClick={() => void print()}>{t('req.print')}</Button>
            {open && store && (
              <Link to={`/requisitions/${requisition.id}/issue`}>
                <Button type="primary">{t('req.issue')}</Button>
              </Link>
            )}
            {mine &&
              can('workflow.requisition.create') &&
              (draft || open || state === 'PENDING_APPROVAL') && (
                <Button
                  danger
                  loading={run.isPending}
                  onClick={() => act({ step: 'cancel', version }, 'req.done.cancel')}
                >
                  {t('req.cancel')}
                </Button>
              )}
          </Space>
        }
      />
      {failure && <Alert type="error" showIcon title={failure} style={{ marginBottom: 12 }} />}
      {requisition.decision_comment && (
        <Alert
          type={state === 'REJECTED' ? 'error' : 'info'}
          showIcon
          title={requisition.decision_comment}
          style={{ marginBottom: 12 }}
        />
      )}
      {draft ? (
        <>
          <RequisitionForm key={version} requisition={requisition} />
          <div className="card">
            <AttachmentList ownerType="workflow.requisition" ownerId={requisition.id} />
          </div>
        </>
      ) : (
        <>
          <div className="card">
            <Descriptions
              size="small"
              column={{ xs: 1, sm: 2, lg: 3 }}
              items={[
                {
                  key: 'by',
                  label: t('req.requester'),
                  children: requisition.requester_name,
                },
                {
                  key: 'unit',
                  label: t('req.unit'),
                  children:
                    (lang === 'bn' && requisition.org_unit_name_bn) ||
                    requisition.org_unit_name_en ||
                    '—',
                },
                { key: 'store', label: t('req.store'), children: requisition.warehouse_code },
                {
                  key: 'state',
                  label: t('req.status'),
                  children: <Tag color={STATE_COLORS[state]}>{t(`req.states.${state}`)}</Tag>,
                },
                {
                  key: 'priority',
                  label: t('req.priority'),
                  children: t(`req.priorities.${requisition.priority}`),
                },
                {
                  key: 'when',
                  label: t('req.requiredBy'),
                  children: formatDay(requisition.required_by, lang),
                },
                ...(open && requisition.expires_at
                  ? [
                      {
                        key: 'expires',
                        label: t('req.collectBefore'),
                        children: formatDateTime(requisition.expires_at, lang),
                      },
                    ]
                  : []),
              ]}
            />
          </div>
          <Lines key={version} requisition={requisition} act={act} working={run.isPending} />
          {open && <Collection requisition={requisition} mine={mine} store={store} act={act} />}
          {requisition.issues.length > 0 && (
            <Issues
              requisition={requisition}
              mine={mine}
              store={store}
              unconfirmed={unconfirmed}
              act={act}
              working={run.isPending}
            />
          )}
          <div className="card">
            <AttachmentList ownerType="workflow.requisition" ownerId={requisition.id} />
          </div>
        </>
      )}
      <ApprovalTimeline
        documentType="requisition"
        documentId={requisition.id}
        warehouse={requisition.warehouse}
        version={version}
        isDraft={false} // a requisition is submitted with its own button
        submitPermission="workflow.requisition.create"
      />
      <AuditTrail objectType="workflow.requisition" objectId={requisition.id} />
    </>
  );
}
