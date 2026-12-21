import { App, Button, Modal, Table } from 'antd';
import { useState } from 'react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';
import { ApiError, errorText } from '@/api/errors';
import { useIdempotencyKey } from '@/api/idempotency';
import { useOpenSessions, useSession, useSessionActions } from '@/api/sessions';
import type { Direction, ScanRow, SessionDetail } from '@/api/sessions';
import { PageHead } from '@/components/PageHead';
import { ScanInput } from '@/components/scan/ScanInput';
import type { ScanMethod, ScanOutcome } from '@/components/scan/ScanInput';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { formatQty } from '@/i18n/decimal';
import { localizeDigits, formatDocNo } from '@/i18n/digits';
import { counters, effective } from './sessionView';

const PATHS = { IN: '/scan/in', OUT: '/scan/out' };
const DOCUMENTS = { IN: '/stock-in', OUT: '/stock-out' };
const MARK = { VALID: '✓', ALREADY_ISSUED: '!', NOT_FOUND: '✕', OUT_OF_SCOPE: '✕' };

export function MassHead({ direction }: { direction: Direction }) {
  const { t } = useTranslation('identification');
  return (
    <PageHead
      title={t(direction === 'IN' ? 'mass.inTitle' : 'mass.outTitle')}
      note={t('mass.note')}
    />
  );
}

/** Before there is a session: the form that starts one, and the ones not yet posted. */
export function SessionStart({ direction, form }: { direction: Direction; form: ReactNode }) {
  const { t } = useTranslation('identification');
  const open = useOpenSessions(direction);
  return (
    <div className="phone">
      {form}
      <div className="phone-section">
        <h2>{t('mass.resume')}</h2>
        {open.isError ? (
          <ErrorState title={t('mass.loadError')} onRetry={() => void open.refetch()} />
        ) : !open.data ? (
          <LoadingState />
        ) : open.data.results.length === 0 ? (
          <EmptyState title={t('mass.noOpen')} />
        ) : (
          <ul className="scanlist">
            {open.data.results.map((s) => (
              <li key={s.id}>
                <div>
                  <b className="mono">{formatDocNo(s.number)}</b>
                  <div className="muted">{s.warehouse_code}</div>
                </div>
                <Link className="scan-row-end" to={`${PATHS[direction]}/${s.id}`}>
                  {t('mass.open')}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

interface Props {
  direction: Direction;
  id: string;
  /** Under the number and warehouse: the receiver or supplier. */
  head: (session: SessionDetail) => ReactNode;
  /** Above the list: what only this direction has. */
  extra?: (session: SessionDetail) => ReactNode;
  onScan: (value: string, method: ScanMethod) => Promise<ScanOutcome>;
  onEdit?: (row: ScanRow) => void;
  /** Why it cannot be posted yet, or null. */
  blocked?: (session: SessionDetail) => string | null;
}

/** The phone screen of one session, like `theme.html#scan`: scan box, counters, list and the actions at the bottom. */
export function SessionScreen({ direction, id, head, extra, onScan, onEdit, blocked }: Props) {
  const { t, i18n } = useTranslation('identification');
  const { modal, message } = App.useApp();
  const navigate = useNavigate();
  const session = useSession(direction, id);
  const actions = useSessionActions(direction);
  const postKey = useIdempotencyKey();
  const [reviewing, setReviewing] = useState(false);
  const lang = i18n.language;
  const num = (value: number) => localizeDigits(value, lang);

  if (session.isError) {
    const missing = session.error instanceof ApiError && session.error.status === 404;
    return (
      <ErrorState
        title={t(missing ? 'mass.notFound' : 'mass.loadError')}
        onRetry={missing ? undefined : () => void session.refetch()}
      />
    );
  }
  if (!session.data) return <LoadingState />;
  const data = session.data;

  if (data.state === 'OPEN' && new Date(data.expires_at) <= new Date()) {
    return (
      <div className="phone phone-section">
        <h2>{t('mass.expired')}</h2>
        <Button
          type="primary"
          block
          size="large"
          loading={actions.discard.isPending}
          onClick={() =>
            actions.discard.mutate(id, { onSuccess: () => void navigate(PATHS[direction]) })
          }
        >
          {t('mass.discard')}
        </Button>
      </div>
    );
  }

  if (data.state !== 'OPEN') {
    return (
      <div className="phone phone-section">
        <h2>
          {data.state === 'POSTED'
            ? t('mass.posted', { number: formatDocNo(data.document_number) })
            : t('mass.expired')}
        </h2>
        {data.document_id && (
          <p>
            <Link to={`${DOCUMENTS[direction]}/${data.document_id}`}>{t('mass.view')}</Link>
          </p>
        )}
        <Button type="primary" block size="large" onClick={() => void navigate(PATHS[direction])}>
          {t('mass.again')}
        </Button>
      </div>
    );
  }

  const rows = data.lines;
  const counts = counters(rows);
  const invalid = counts.scanned - counts.valid;
  const first = rows.find((r) => r.result === 'VALID');
  const why = blocked?.(data) ?? null;

  const confirmPost = () =>
    modal.confirm({
      title: t('mass.confirm', { count: num(counts.valid) }),
      content: invalid > 0 ? t('mass.leftOut', { count: num(invalid) }) : undefined,
      okText: t('mass.post', { count: num(counts.valid) }),
      cancelText: t('mass.cancel'),
      onOk: () =>
        actions.post
          .mutateAsync({ id, key: postKey.key(), excludeInvalid: invalid > 0 })
          .then(() => postKey.renew())
          .catch((error: unknown) => {
            if (error instanceof ApiError && error.status > 0) postKey.renew();
            void message.error(errorText(error));
          }),
    });

  const confirmDiscard = () =>
    modal.confirm({
      title: t('mass.discardConfirm'),
      okText: t('mass.discard'),
      okButtonProps: { danger: true },
      cancelText: t('mass.cancel'),
      onOk: () => actions.discard.mutateAsync(id).then(() => navigate(PATHS[direction])),
    });

  const describe = (row: ScanRow) => {
    if (row.result !== 'VALID') {
      const reason = row.reason ? ` ${t(`mass.reason.${row.reason}`)}` : '';
      return `${t(`mass.result.${row.result}`, { note: row.note })}${reason}`;
    }
    const values = direction === 'IN' && first ? effective(row, first) : null;
    const name = values
      ? (lang === 'bn' && values.nameBn) || values.nameEn
      : (lang === 'bn' && row.item_name_bn) || row.item_name_en;
    const parts = [name, values ? values.location : row.location_code, values?.lot];
    if (values && values.qty) parts.push(`× ${formatQty(values.qty, lang)}`);
    return parts.filter(Boolean).join(' · ');
  };

  const counter = (label: string, value: number, tone = '') => (
    <div className={`counter ${tone}`} data-testid={`counter-${label}`}>
      <b>{num(value)}</b>
      <span>{t(`mass.${label}`)}</span>
    </div>
  );

  return (
    <div className="phone">
      <div className="phone-top">
        <b className="mono">{formatDocNo(data.number)}</b> · {data.warehouse_code}
        <div>{head(data)}</div>
      </div>
      <div className="phone-section">
        <ScanInput
          keepDefault
          label={t(direction === 'IN' ? 'mass.scanIn' : 'mass.scan')}
          onScan={onScan}
        />
      </div>
      <div className={direction === 'IN' ? 'counters three' : 'counters'}>
        {counter('scanned', counts.scanned)}
        {counter('valid', counts.valid, 'ok')}
        {direction === 'OUT' && counter('issued', counts.issued, 'warn')}
        {direction === 'OUT'
          ? counter('missing', counts.missing, 'bad')
          : counter('invalid', invalid, 'bad')}
      </div>
      {extra?.(data)}
      {rows.length === 0 ? (
        <EmptyState title={t('mass.empty')} />
      ) : (
        <ul className="scanlist" aria-live="polite">
          {[...rows].reverse().map((row) => (
            <li key={row.id}>
              <span className={`scan-mark ${row.result}`} aria-hidden>
                {MARK[row.result]}
              </span>
              <div className="scan-row-text">
                <b className="mono">
                  {row.oid ||
                    row.serial_no ||
                    row.value ||
                    t('mass.row', { number: num(row.row_no) })}
                </b>
                <div className="muted">{describe(row)}</div>
              </div>
              <span className="scan-row-end">
                {onEdit && (
                  <Button type="link" onClick={() => onEdit(row)}>
                    {t('mass.edit')}
                  </Button>
                )}
                <Button
                  type="link"
                  onClick={() =>
                    actions.removeRow.mutate(
                      { id, line: row.id },
                      { onError: (error) => void message.error(errorText(error)) },
                    )
                  }
                >
                  {t('mass.remove')}
                </Button>
              </span>
            </li>
          ))}
        </ul>
      )}
      <div className="scan-actions">
        {why && <div className="scan-why">{why}</div>}
        <Button danger onClick={confirmDiscard}>
          {t('mass.discard')}
        </Button>
        <Button onClick={() => setReviewing(true)} disabled={counts.valid === 0}>
          {t('mass.review')}
        </Button>
        <Button
          type="primary"
          disabled={counts.valid === 0 || why !== null}
          loading={actions.post.isPending}
          onClick={confirmPost}
        >
          {t('mass.post', { count: num(counts.valid) })}
        </Button>
      </div>
      {reviewing && (
        <Review direction={direction} rows={rows} onClose={() => setReviewing(false)} />
      )}
    </div>
  );
}

/** What will be posted, added up by item and place. */
function Review({
  direction,
  rows,
  onClose,
}: {
  direction: Direction;
  rows: ScanRow[];
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('identification');
  const lang = i18n.language;
  const valid = rows.filter((r) => r.result === 'VALID');
  const first = valid[0];
  const groups = new Map<string, { item: string; location: string; lot: string; qty: number }>();
  for (const row of valid) {
    if (!first) break;
    const values =
      direction === 'IN'
        ? effective(row, first)
        : { itemCode: row.item_code, location: row.location_code, lot: row.lot_no };
    const key = [values.itemCode, values.location, values.lot].join('|');
    const group = groups.get(key) ?? {
      item: values.itemCode,
      location: values.location,
      lot: values.lot,
      qty: 0,
    };
    group.qty += Number(row.qty ?? 1);
    groups.set(key, group);
  }
  return (
    <Modal
      open
      title={t('mass.review')}
      onCancel={onClose}
      footer={<Button onClick={onClose}>{t('mass.close')}</Button>}
    >
      <Table
        aria-label={t('mass.review')}
        size="small"
        pagination={false}
        scroll={{ x: 'max-content' }}
        rowKey={(x) => [x.item, x.location, x.lot].join('|')}
        dataSource={[...groups.values()]}
        columns={[
          { title: t('mass.items'), dataIndex: 'item' },
          { title: t('mass.location'), dataIndex: 'location' },
          { title: t('mass.lot'), dataIndex: 'lot' },
          {
            title: t('mass.total'),
            key: 'qty',
            align: 'right',
            render: (_, x) => formatQty(String(x.qty), lang),
          },
        ]}
      />
    </Modal>
  );
}
