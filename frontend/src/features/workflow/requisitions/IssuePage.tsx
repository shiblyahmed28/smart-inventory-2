import { formatDocNo } from '@/i18n/digits';
import { Alert, App as AntApp, Button, Space, Tag } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams } from 'react-router';
import { errorText, ApiError } from '@/api/errors';
import { useIdempotencyKey } from '@/api/idempotency';
import { OPEN_STATES, useRequisition, useRequisitionActions } from '@/api/requisitions';
import type { RequisitionDetail } from '@/api/requisitions';
import { resolveScan } from '@/api/scan';
import { PageHead } from '@/components/PageHead';
import { ScanInput } from '@/components/scan/ScanInput';
import type { ScanMethod } from '@/components/scan/ScanInput';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { formatQty } from '@/i18n/decimal';
import { itemName } from '../../inventory/common';
import { heldIn } from '../../inventory/dimensions';
import { useDimensions } from '@/api/pools';
import { applyScan, picksOf, rowsFrom } from './picking';
import type { PickRow } from './picking';
import { QtyField } from '@/components/QtyField';

/** The keeper's screen, made for a phone: what to take, from where, scanned if wished. */
export default function IssuePage() {
  const { id } = useParams();
  const { t } = useTranslation('workflow');
  const found = useRequisition(id);
  if (found.isLoading) return <LoadingState />;
  if (found.error instanceof ApiError && found.error.status === 404)
    return <ErrorState title={t('req.notFound')} />;
  if (found.isError || !found.data)
    return <ErrorState title={t('req.loadError')} onRetry={() => void found.refetch()} />;
  return <Picking key={found.data.version} requisition={found.data} />;
}
export { IssuePage as Component };

function Picking({ requisition }: { requisition: RequisitionDetail }) {
  const { t, i18n } = useTranslation('workflow');
  const dims = useDimensions();
  const lang = i18n.language;
  const navigate = useNavigate();
  const { message } = AntApp.useApp();
  const { run } = useRequisitionActions();
  const idempotency = useIdempotencyKey();
  const [rows, setRows] = useState<PickRow[]>(() => rowsFrom(requisition.lines, requisition.holds));
  const [failure, setFailure] = useState<string>();
  const open = OPEN_STATES.includes(requisition.state);
  const back = `/requisitions/${requisition.id}`;
  const picks = picksOf(rows);

  const scan = async (value: string, method: ScanMethod) => {
    try {
      const resolved = await resolveScan(value);
      const next = applyScan(rows, resolved, value, method);
      if (!next) return { ok: false, text: t('req.scanNone', { value }) };
      idempotency.renew();
      setRows(next);
      return { ok: true, text: t('req.scanOk', { value }) };
    } catch (error) {
      return { ok: false, text: errorText(error) };
    }
  };

  const send = (action: 'issue' | 'reserve') => {
    setFailure(undefined);
    run.mutate(
      action === 'issue'
        ? { id: requisition.id, step: 'issue', body: { picks }, key: idempotency.key() }
        : { id: requisition.id, step: 'reserve', key: idempotency.key() },
      {
        onSuccess: () => {
          idempotency.renew();
          void message.success(t(`req.done.${action}`));
          if (action === 'issue') navigate(back);
        },
        onError: (error) => {
          idempotency.renew();
          setFailure(errorText(error));
        },
      },
    );
  };

  return (
    <>
      <PageHead
        title={t('req.issueTitle', { number: formatDocNo(requisition.number) })}
        note={`${requisition.requester_name} · ${requisition.warehouse_code}`}
        actions={
          <Link to={back}>
            <Button>{t('req.back')}</Button>
          </Link>
        }
      />
      {failure && <Alert type="error" showIcon title={failure} style={{ marginBottom: 12 }} />}
      {!open ? (
        <div className="card">
          <EmptyState title={t('req.nothingToIssue')} />
        </div>
      ) : (
        <div className="card stack">
          <ScanInput label={t('req.scan')} onScan={scan} />
          {rows.length === 0 && <EmptyState title={t('req.noHolds')} text={t('req.noHoldsText')} />}
          {rows.map((row) => (
            <fieldset key={row.key} className="import-options doc-head">
              <legend>
                <span className="mono">{row.line.item_code}</span> {itemName(row.line, lang)}
              </legend>
              <div>
                {t('req.takeFrom')} <span className="mono">{row.location_code}</span>
                {row.lot_no && <span className="muted"> · {row.lot_no}</span>}
                <span className="muted">{heldIn(row, dims)}</span>
                {row.unit_oid && <span className="mono"> · {row.unit_oid}</span>}
                <div className="muted">
                  {t('req.held', {
                    qty: formatQty(row.qty, lang, row.line.base_uom_code),
                    unit: row.line.base_uom_code,
                  })}
                </div>
              </div>
              <Space wrap>
                <QtyField
                  uom={row.line.base_uom_code}
                  aria-label={t('req.takeQty', { item: row.line.item_code })}
                  suffix={row.line.base_uom_code}
                  value={row.take}
                  onChange={(take) => {
                    idempotency.renew();
                    setRows((all) => all.map((r) => (r.key === row.key ? { ...r, take } : r)));
                  }}
                />
                {row.scanned.length > 0 && <Tag color="success">{t('req.scanned')}</Tag>}
              </Space>
            </fieldset>
          ))}
          <Space wrap>
            <Button
              type="primary"
              disabled={picks.length === 0}
              loading={run.isPending}
              onClick={() => send('issue')}
            >
              {t('req.doIssue')}
            </Button>
            <Button onClick={() => send('reserve')}>{t('req.holdAgain')}</Button>
          </Space>
        </div>
      )}
    </>
  );
}
