import { Alert, App as AntApp, Button, Input, Select, Space } from 'antd';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { useDocumentActions, useReasons, useStatuses } from '@/api/documents';
import type { DocumentBody, DocumentDetail } from '@/api/documents';
import { ApiError, errorText } from '@/api/errors';
import { useIdempotencyKey } from '@/api/idempotency';
import { useCan } from '@/auth/useCan';
import { PartyPicker } from '@/components/PartyPicker';
import { ErrorState, LoadingState } from '@/components/states';
import { SupplierPicker } from '@/components/SupplierPicker';
import { WarehousePicker } from '@/components/WarehousePicker';
import { formatQty } from '@/i18n/decimal';
import { localizeDigits, formatDocNo } from '@/i18n/digits';
import type { KindConfig } from './config';
import { LineFields, statusName } from './LineFields';
import { LineScanner } from './LineScanner';
import { emptyLine, fromServer, ready, toBody, totalQty } from './lines';
import type { Line } from './lines';

export interface Failure {
  text: string;
  lines: Record<number, string>;
}

export function failureOf(error: unknown, language: string): Failure {
  if (!(error instanceof ApiError)) return { text: errorText(error), lines: {} };
  const lines: Record<number, string> = {};
  for (const d of error.details ?? []) {
    const found = /^lines\[(\d+)\]/.exec(String(d.field ?? ''));
    if (found) {
      lines[Number(found[1])] = language === 'bn' ? error.localized('bn') : String(d.message ?? '');
    }
  }
  return { text: error.localized(language), lines };
}

/** The header and lines of a draft: a new one, or an existing one being changed. */
export function DocumentForm({
  config,
  document,
  initialFailure,
}: {
  config: KindConfig;
  document?: DocumentDetail;
  initialFailure?: Failure;
}) {
  const { kind } = config;
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const can = useCan();
  const navigate = useNavigate();
  const { message } = AntApp.useApp();
  const actions = useDocumentActions(kind);
  const statusesQuery = useStatuses();
  const reasonsQuery = useReasons();
  const statuses = statusesQuery.data ?? [];
  const saveKey = useIdempotencyKey();
  const postKey = useIdempotencyKey();
  const cancelKey = useIdempotencyKey();
  // a second click while the first is on its way does nothing
  const busy = useRef(false);
  const [working, setWorking] = useState(false);
  const [dirty, setDirty] = useState(!document);
  const [version, setVersion] = useState(document?.version ?? 0);
  const [warehouse, setWarehouse] = useState<string | null>(document?.warehouse ?? null);
  const [supplier, setSupplier] = useState<string | null>(document?.supplier ?? null);
  const [party, setParty] = useState<string | null>(document?.counterparty ?? null);
  const [reason, setReason] = useState(document?.reason_code ?? '');
  const [reference, setReference] = useState(document?.reference_no ?? '');
  const [purpose, setPurpose] = useState(document?.purpose ?? '');
  const [remarks, setRemarks] = useState(document?.remarks ?? '');
  const [lines, setLines] = useState<Line[]>(() =>
    document ? document.lines.map(fromServer) : [emptyLine()],
  );
  const [failure, setFailure] = useState<Failure | undefined>(initialFailure);

  // anything edited makes it another request
  const total = totalQty(lines);
  const edited = () => {
    saveKey.renew();
    postKey.renew();
    setDirty(true);
    setFailure(undefined);
  };
  const set =
    <T,>(apply: (value: T) => void) =>
    (value: T) => {
      edited();
      apply(value);
    };
  const change = (id: string, part: Partial<Line>) => {
    edited();
    setLines((all) => all.map((l) => (l.id === id ? { ...l, ...part } : l)));
  };

  const complete =
    Boolean(warehouse) &&
    statuses.length > 0 &&
    lines.every((l) => ready(kind, l)) &&
    (config.party !== 'required' || Boolean(party)) &&
    (!config.reason || Boolean(reason));

  const body = (): DocumentBody => ({
    ...(!document && { warehouse: warehouse as string }),
    ...(config.supplier && { supplier }),
    ...(config.party !== 'none' && { counterparty: party }),
    ...(config.reason && { reason_code: reason }),
    ...(config.reference && { reference_no: reference }),
    ...(config.purpose && { purpose }),
    remarks,
    lines: lines.map((l) => toBody(kind, l, statuses)),
  });

  const save = async (): Promise<DocumentDetail | undefined> => {
    if (!document) return actions.create.mutateAsync({ body: body(), key: saveKey.key() });
    if (!dirty) return undefined;
    const saved = await actions.update.mutateAsync({
      id: document.id,
      version,
      body: body(),
      key: saveKey.key(),
    });
    setVersion(saved.version);
    setDirty(false);
    return saved;
  };

  const run = async (post: boolean) => {
    if (busy.current) return;
    busy.current = true;
    setWorking(true);
    setFailure(undefined);
    let id = document?.id;
    try {
      const saved = await save();
      id = saved?.id ?? id;
      if (post) {
        const posted = await actions.post.mutateAsync({
          id: id as string,
          version: saved?.version ?? version,
          key: postKey.key(),
        });
        // a chain with more steps: the approval was recorded and the draft waits for the next person
        if (posted.state !== 'DRAFT') {
          void message.success(t('doc.posted', { number: formatDocNo(posted.number) }));
        }
        posted.warnings.forEach(
          (warning) => void message.warning(t(`warnings.${warning.split(':')[0]}`, warning)),
        );
      } else {
        void message.success(t('doc.saved'));
      }
      if (!document) navigate(`/${kind}/${id}`, { replace: true });
    } catch (error) {
      // an answer from the API is final for this key; a lost connection is retried with the same one
      if (error instanceof ApiError && error.status > 0) postKey.renew();
      const found = failureOf(error, lang);
      // the draft was made, only posting was refused: go to it, with the reason
      if (!document && id) navigate(`/${kind}/${id}`, { replace: true, state: found });
      else setFailure(found);
    } finally {
      busy.current = false;
      setWorking(false);
    }
  };

  const cancel = async () => {
    if (!document || busy.current) return;
    busy.current = true;
    try {
      await actions.cancel.mutateAsync({ id: document.id, version, key: cancelKey.key() });
      void message.success(t('doc.cancelled'));
    } catch (error) {
      setFailure(failureOf(error, lang));
    } finally {
      busy.current = false;
    }
  };

  if (statusesQuery.isLoading || reasonsQuery.isLoading) return <LoadingState />;
  if (statusesQuery.isError || reasonsQuery.isError)
    return (
      <ErrorState
        title={t('doc.loadError')}
        onRetry={() => {
          void statusesQuery.refetch();
          void reasonsQuery.refetch();
        }}
      />
    );

  const input = (
    field: 'reference' | 'purpose' | 'remarks',
    value: string,
    apply: (v: string) => void,
    maxLength: number,
  ) => (
    <div>
      <label htmlFor={`doc-${field}`}>{t(`doc.${field}`)}</label>
      <Input
        id={`doc-${field}`}
        maxLength={maxLength}
        value={value}
        onChange={(e) => set(apply)(e.target.value)}
      />
    </div>
  );

  return (
    <div className="card stack">
      <div className="import-options doc-head">
        <div>
          <label htmlFor="doc-warehouse">{t('doc.warehouse')}</label>
          <div>
            <WarehousePicker
              id="doc-warehouse"
              value={warehouse}
              disabled={Boolean(document)}
              onChange={(id: string | null) => {
                edited();
                setWarehouse(id);
                setLines((all) => all.map((l) => ({ ...l, location: null, lot: '', unit: '' })));
              }}
            />
          </div>
        </div>
        {config.supplier && can('masterdata.supplier.view') && (
          <div>
            <label htmlFor="doc-supplier">{t('doc.supplier')}</label>
            <div>
              <SupplierPicker id="doc-supplier" value={supplier} onChange={set(setSupplier)} />
            </div>
          </div>
        )}
        {config.party !== 'none' && (
          <div>
            <label htmlFor="doc-party">{t(`doc.party.${kind}`)}</label>
            <div>
              <PartyPicker id="doc-party" value={party} onChange={set(setParty)} />
            </div>
          </div>
        )}
        {config.reason && (
          <div>
            <label htmlFor="doc-reason">{t('doc.reason')}</label>
            <div>
              <Select
                id="doc-reason"
                style={{ minWidth: 220 }}
                value={reason || undefined}
                onChange={set(setReason)}
                options={(reasonsQuery.data ?? []).map((r) => ({
                  value: r.code,
                  label: statusName(r, lang),
                }))}
              />
            </div>
          </div>
        )}
        {config.reference && input('reference', reference, setReference, 80)}
        {config.purpose && input('purpose', purpose, setPurpose, 300)}
        {input('remarks', remarks, setRemarks, 1000)}
      </div>
      <LineScanner
        kind={kind}
        warehouse={warehouse}
        lines={lines}
        onLines={(next) => {
          edited();
          setLines(next);
        }}
      />
      {lines.map((line, index) => (
        <LineFields
          key={line.id}
          kind={kind}
          line={line}
          number={index + 1}
          warehouse={warehouse ?? undefined}
          statuses={statuses}
          error={failure?.lines[index]}
          onChange={(part) => change(line.id, part)}
          onRemove={
            lines.length > 1
              ? () => {
                  edited();
                  setLines((all) => all.filter((l) => l.id !== line.id));
                }
              : undefined
          }
        />
      ))}
      <div className="muted">
        {t('doc.total', { count: localizeDigits(lines.length, lang) })}
        {total && ` · ${t('doc.totalQty', { qty: formatQty(total, lang) })}`}
      </div>
      {failure && <Alert type="error" showIcon title={failure.text} />}
      <Space wrap>
        <Button
          onClick={() => {
            edited();
            setLines((all) => [...all, emptyLine()]);
          }}
        >
          {t('doc.add')}
        </Button>
        <Button disabled={!complete || !dirty || working} onClick={() => void run(false)}>
          {t('doc.save')}
        </Button>
        <Button
          type="primary"
          loading={working}
          disabled={!complete}
          onClick={() => void run(true)}
        >
          {t('doc.post')}
        </Button>
        {document && (
          <Button danger disabled={working} onClick={() => void cancel()}>
            {t('doc.cancel')}
          </Button>
        )}
      </Space>
      <div className="muted">{t('doc.hint')}</div>
    </div>
  );
}
