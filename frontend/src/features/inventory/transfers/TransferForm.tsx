import { Alert, App as AntApp, Button, Input, Select, Space } from 'antd';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { useStatuses } from '@/api/documents';
import { useIdempotencyKey } from '@/api/idempotency';
import { useDestinations, useTransferActions } from '@/api/transfers';
import type { TransferBody, TransferDetail } from '@/api/transfers';
import { useCan } from '@/auth/useCan';
import { ErrorState, LoadingState } from '@/components/states';
import { WarehousePicker } from '@/components/WarehousePicker';
import { localizeDigits } from '@/i18n/digits';
import { failureOf } from '../documents/DocumentForm';
import type { Failure } from '../documents/DocumentForm';
import { LineFields } from '../documents/LineFields';
import { LineScanner } from '../documents/LineScanner';
import { emptyLine } from '../documents/lines';
import type { Line } from '../documents/lines';

const plain = (qty: string) => (qty.includes('.') ? qty.replace(/\.?0+$/, '') : qty);

const fromServer = (l: TransferDetail['lines'][number]): Line => ({
  ...emptyLine(),
  id: l.id,
  item: l.item,
  location: l.from_location,
  pool: l.pool ?? '',
  grade: l.grade ?? '',
  qty: plain(l.qty),
  uom: l.uom,
  lot: l.lot ?? '',
  unit: l.unit ?? '',
  identification_method: l.identification_method ?? 'MANUAL',
  scanned_values: l.scanned_values ?? [],
});

const toBody = (l: Line): Record<string, string | string[]> => ({
  ...(l.scanned_values.length > 0 && {
    identification_method: l.identification_method,
    scanned_values: l.scanned_values,
  }),
  ...Object.fromEntries(
    Object.entries({
      item: l.item ?? '',
      qty: l.qty,
      uom: l.uom,
      from_location: l.location ?? '',
      pool: l.pool,
      grade: l.grade,
      lot: l.lot,
      unit: l.unit,
    }).filter(([, v]) => v !== ''),
  ),
});

/** A draft transfer: the two warehouses and what to send from which place. */
export function TransferForm({ transfer }: { transfer?: TransferDetail }) {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const can = useCan();
  const navigate = useNavigate();
  const { message } = AntApp.useApp();
  const actions = useTransferActions();
  const destinations = useDestinations();
  const statusesQuery = useStatuses();
  const saveKey = useIdempotencyKey();
  const stepKey = useIdempotencyKey();
  const busy = useRef(false);
  const [working, setWorking] = useState(false);
  const [dirty, setDirty] = useState(!transfer);
  const [version, setVersion] = useState(transfer?.version ?? 0);
  const [source, setSource] = useState<string | null>(transfer?.source_warehouse ?? null);
  const [destination, setDestination] = useState<string | null>(
    transfer?.destination_warehouse ?? null,
  );
  const [reference, setReference] = useState(transfer?.reference_no ?? '');
  const [remarks, setRemarks] = useState(transfer?.remarks ?? '');
  const [lines, setLines] = useState<Line[]>(() =>
    transfer ? transfer.lines.map(fromServer) : [emptyLine()],
  );
  const [failure, setFailure] = useState<Failure>();

  const edited = () => {
    saveKey.renew();
    stepKey.renew();
    setDirty(true);
    setFailure(undefined);
  };
  const change = (id: string, part: Partial<Line>) => {
    edited();
    setLines((all) => all.map((l) => (l.id === id ? { ...l, ...part } : l)));
  };
  const complete =
    Boolean(source && destination && source !== destination) &&
    lines.every((l) => l.item && l.location && /[1-9]/.test(l.qty));

  const body = (): TransferBody => ({
    ...(!transfer && {
      source_warehouse: source as string,
      destination_warehouse: destination as string,
    }),
    reference_no: reference,
    remarks,
    lines: lines.map(toBody),
  });

  const run = async (step?: 'approve' | 'dispatch' | 'cancel') => {
    if (busy.current) return;
    busy.current = true;
    setWorking(true);
    setFailure(undefined);
    let id = transfer?.id;
    try {
      let at = version;
      if (!transfer) {
        id = (await actions.create.mutateAsync({ body: body(), key: saveKey.key() })).id;
      } else if (dirty && step !== 'cancel') {
        const saved = await actions.update.mutateAsync({
          id: transfer.id,
          version: at,
          body: body(),
          key: saveKey.key(),
        });
        at = saved.version;
        setVersion(at);
        setDirty(false);
      }
      if (step) {
        const done = await actions.step.mutateAsync({ id: id as string, step, key: stepKey.key() });
        // a chain with more steps: the approval was recorded and the draft waits for the next person
        if (step === 'approve' && done.state === 'DRAFT') {
          void message.warning(t('warnings.approval_pending'));
        } else void message.success(t(`transfer.done.${step}`));
      } else {
        void message.success(t('doc.saved'));
      }
      if (!transfer) navigate(`/transfers/${id}`, { replace: true });
    } catch (error) {
      stepKey.renew();
      const found = failureOf(error, lang);
      if (!transfer && id) navigate(`/transfers/${id}`, { replace: true });
      setFailure(found);
    } finally {
      busy.current = false;
      setWorking(false);
    }
  };

  if (destinations.isLoading || statusesQuery.isLoading) return <LoadingState />;
  if (destinations.isError || statusesQuery.isError)
    return (
      <ErrorState
        title={t('transfer.loadError')}
        onRetry={() => {
          void destinations.refetch();
          void statusesQuery.refetch();
        }}
      />
    );

  return (
    <div className="card stack">
      <div className="import-options doc-head">
        <div>
          <label htmlFor="transfer-source">{t('transfer.source')}</label>
          <div>
            <WarehousePicker
              id="transfer-source"
              value={source}
              disabled={Boolean(transfer)}
              onChange={(id: string | null) => {
                edited();
                setSource(id);
                setLines((all) => all.map((l) => ({ ...l, location: null, lot: '', unit: '' })));
              }}
            />
          </div>
        </div>
        <div>
          <label htmlFor="transfer-destination">{t('transfer.destination')}</label>
          <Select
            id="transfer-destination"
            showSearch
            optionFilterProp="label"
            disabled={Boolean(transfer)}
            value={destination ?? undefined}
            onChange={(v: string) => {
              edited();
              setDestination(v);
            }}
            options={(destinations.data ?? [])
              .filter((w) => w.id !== source)
              .map((w) => ({
                value: w.id,
                label: `${w.code} · ${(lang === 'bn' && w.name_bn) || w.name_en}`,
              }))}
          />
        </div>
        <div>
          <label htmlFor="transfer-reference">{t('doc.reference')}</label>
          <Input
            id="transfer-reference"
            maxLength={80}
            value={reference}
            onChange={(e) => {
              edited();
              setReference(e.target.value);
            }}
          />
        </div>
        <div>
          <label htmlFor="transfer-remarks">{t('doc.remarks')}</label>
          <Input
            id="transfer-remarks"
            maxLength={1000}
            value={remarks}
            onChange={(e) => {
              edited();
              setRemarks(e.target.value);
            }}
          />
        </div>
      </div>
      <LineScanner
        kind="stock-out"
        warehouse={source}
        lines={lines}
        onLines={(next) => {
          edited();
          setLines(next);
        }}
      />
      {lines.map((line, index) => (
        <LineFields
          key={line.id}
          kind="stock-out"
          forTransfer
          line={line}
          number={index + 1}
          warehouse={source ?? undefined}
          statuses={statusesQuery.data ?? []}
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
      <div className="muted">{t('doc.total', { count: localizeDigits(lines.length, lang) })}</div>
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
        <Button disabled={!complete || !dirty || working} onClick={() => void run()}>
          {t('doc.save')}
        </Button>
        {source && can('inventory.transfer.approve', source) && (
          <Button disabled={!complete || working} onClick={() => void run('approve')}>
            {t('transfer.approve')}
          </Button>
        )}
        {source && can('inventory.transfer.dispatch', source) && (
          <Button
            type="primary"
            loading={working}
            disabled={!complete}
            onClick={() => void run('dispatch')}
          >
            {t('transfer.dispatch')}
          </Button>
        )}
        {transfer && (
          <Button danger disabled={working} onClick={() => void run('cancel')}>
            {t('doc.cancel')}
          </Button>
        )}
      </Space>
      <div className="muted">{t('transfer.hint')}</div>
    </div>
  );
}
