import { Alert, App as AntApp, Button, Input, Select, Space } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { errorText } from '@/api/errors';
import { useIdempotencyKey } from '@/api/idempotency';
import { localName, useRecord } from '@/api/masterdata';
import type { Item } from '@/api/masterdata';
import { useAllRows } from '@/api/paged';
import { PRIORITIES, useRequisitionActions, useStores } from '@/api/requisitions';
import type { Priority, RequisitionDetail } from '@/api/requisitions';
import { ItemPicker } from '@/components/ItemPicker';
import { ErrorState, LoadingState } from '@/components/states';
import { failureOf } from '../../inventory/documents/DocumentForm';
import { QtyField } from '@/components/QtyField';

interface Row {
  key: number;
  item: string | null;
  qty: string;
  uom?: string;
}

/** The unit the quantity is asked in: the one the line was saved with, else the item's issue unit. */
/** The code of the unit this line is written in. */
function useUnitCode(row: Row): string | undefined {
  const item = useRecord<Item>('items', row.item);
  const units = useAllRows<{ id: string; code: string }>('uoms', '/api/v1/uoms/');
  const id = row.uom ?? item.data?.issue_uom;
  return units.data?.results.find((u) => u.id === id)?.code;
}

function Quantity({ row, onChange }: { row: Row; onChange: (qty: string) => void }) {
  const { t } = useTranslation('workflow');
  const code = useUnitCode(row);
  return (
    <>
      <QtyField
        uom={code}
        aria-label={t('req.qty')}
        placeholder={t('req.qty')}
        value={row.qty}
        onChange={onChange}
      />
      {row.item && <span className="muted">{code}</span>}
    </>
  );
}

/** A new requisition, or a draft being changed. Written for a phone first: one card per item. */
export function RequisitionForm({ requisition }: { requisition?: RequisitionDetail }) {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const navigate = useNavigate();
  const { message } = AntApp.useApp();
  const stores = useStores();
  const { save, run } = useRequisitionActions();
  const idempotency = useIdempotencyKey();
  const [warehouse, setWarehouse] = useState(requisition?.warehouse);
  const [priority, setPriority] = useState<Priority>(requisition?.priority ?? 'NORMAL');
  const [requiredBy, setRequiredBy] = useState(requisition?.required_by ?? '');
  const [purpose, setPurpose] = useState(requisition?.purpose ?? '');
  const [rows, setRows] = useState<Row[]>(
    requisition?.lines.map((l, i) => ({
      key: i,
      item: l.item,
      qty: l.qty.replace(/\.?0+$/, ''),
      uom: l.uom,
    })) ?? [{ key: 0, item: null, qty: '' }],
  );
  const [failure, setFailure] = useState<{ text: string; lines: Record<number, string> }>();
  const working = save.isPending || run.isPending;

  if (stores.isLoading) return <LoadingState />;
  if (stores.isError)
    return <ErrorState title={t('req.loadError')} onRetry={() => void stores.refetch()} />;

  const change = (key: number, patch: Partial<Row>) => {
    idempotency.renew();
    setRows((all) => all.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  };
  const filled = rows.filter((r) => r.item && Number(r.qty) > 0);
  const complete = Boolean(warehouse) && filled.length > 0 && filled.length === rows.length;

  const send = async (submit: boolean) => {
    setFailure(undefined);
    let saved: RequisitionDetail | undefined;
    try {
      saved = await save.mutateAsync({
        id: requisition?.id,
        version: requisition?.version,
        body: {
          warehouse: warehouse!,
          priority,
          required_by: requiredBy || null,
          purpose: purpose.trim(),
          lines: filled.map((r) => ({
            item: r.item!,
            qty: r.qty,
            ...(r.uom ? { uom: r.uom } : {}),
          })),
        },
        key: idempotency.key(),
      });
      idempotency.renew();
      if (submit) {
        await run.mutateAsync({
          id: saved.id,
          step: 'submit',
          version: saved.version,
          key: idempotency.key(),
        });
        idempotency.renew();
      }
      void message.success(t(submit ? 'req.done.submit' : 'req.done.save'));
      navigate(`/requisitions/${saved.id}`, { replace: true });
    } catch (error) {
      idempotency.renew();
      // the draft was made, only the submit was refused: go to it and say why
      if (!requisition && saved) {
        void message.error(errorText(error), 6);
        navigate(`/requisitions/${saved.id}`, { replace: true });
      } else setFailure(failureOf(error, lang));
    }
  };

  return (
    <div className="card stack">
      {failure && <Alert type="error" showIcon title={failure.text} />}
      <div className="import-options doc-head">
        <label>
          {t('req.store')}
          <Select
            aria-label={t('req.store')}
            value={warehouse}
            onChange={(v) => {
              idempotency.renew();
              setWarehouse(v);
            }}
            options={stores.data?.map((s) => ({
              value: s.id,
              label: `${s.code} · ${localName(s, lang)}`,
            }))}
          />
        </label>
        <label>
          {t('req.priority')}
          <Select
            aria-label={t('req.priority')}
            value={priority}
            onChange={(v: Priority) => {
              idempotency.renew();
              setPriority(v);
            }}
            options={PRIORITIES.map((v) => ({ value: v, label: t(`req.priorities.${v}`) }))}
          />
        </label>
        <label>
          {t('req.requiredBy')}
          <Input
            type="date"
            value={requiredBy}
            onChange={(e) => {
              idempotency.renew();
              setRequiredBy(e.target.value);
            }}
          />
        </label>
        <label>
          {t('req.purpose')}
          <Input
            value={purpose}
            maxLength={500}
            onChange={(e) => {
              idempotency.renew();
              setPurpose(e.target.value);
            }}
          />
        </label>
      </div>
      {rows.map((row, number) => (
        <fieldset key={row.key} className="import-options doc-head">
          <legend>{t('req.line', { number: number + 1 })}</legend>
          <div>
            <ItemPicker
              placeholder={t('req.item')}
              value={row.item}
              onChange={(item) => change(row.key, { item, uom: undefined })}
            />
          </div>
          <Space>
            <Quantity row={row} onChange={(qty) => change(row.key, { qty })} />
          </Space>
          {rows.length > 1 && (
            <Button
              danger
              onClick={() => {
                idempotency.renew();
                setRows((all) => all.filter((r) => r.key !== row.key));
              }}
            >
              {t('req.removeLine')}
            </Button>
          )}
          {failure?.lines[number] && <Alert type="error" showIcon title={failure.lines[number]} />}
        </fieldset>
      ))}
      <Space wrap>
        <Button
          onClick={() => {
            idempotency.renew();
            setRows((all) => [
              ...all,
              { key: Math.max(...all.map((r) => r.key)) + 1, item: null, qty: '' },
            ]);
          }}
        >
          {t('req.addLine')}
        </Button>
        <Button disabled={!complete} loading={working} onClick={() => void send(false)}>
          {t('req.save')}
        </Button>
        <Button
          type="primary"
          disabled={!complete}
          loading={working}
          onClick={() => void send(true)}
        >
          {t('req.submit')}
        </Button>
      </Space>
    </div>
  );
}
