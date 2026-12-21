import { formatDocNo } from '@/i18n/digits';
import { Alert, Input, Modal, Radio, Select } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useIdempotencyKey } from '@/api/idempotency';
import { useTransferActions } from '@/api/transfers';
import type { TransferDetail, TransferStep } from '@/api/transfers';
import { useCan } from '@/auth/useCan';
import { LocationTreeSelect } from '@/components/LocationTreeSelect';
import { formatQty } from '@/i18n/decimal';
import { itemName } from '../common';
import { failureOf } from '../documents/DocumentForm';
import { hasQty } from './common';
import { QtyField } from '@/components/QtyField';

function useStep(transfer: TransferDetail, step: TransferStep, onClose: () => void) {
  const { i18n } = useTranslation();
  const { step: mutation } = useTransferActions();
  const idempotency = useIdempotencyKey();
  const [failure, setFailure] = useState<string>();
  return {
    failure,
    pending: mutation.isPending,
    edited: () => {
      idempotency.renew();
      setFailure(undefined);
    },
    send: (body: object) =>
      mutation.mutate(
        { id: transfer.id, step, body, key: idempotency.key() },
        {
          onSuccess: onClose,
          onError: (error) => {
            idempotency.renew();
            setFailure(failureOf(error, i18n.language).text);
          },
        },
      ),
  };
}

interface Entry {
  qty?: string;
  location?: string | null;
  status?: string;
}

/** What arrived, line by line. An empty quantity is all that is on the road. */
export function ReceiveDialog({
  transfer,
  onClose,
}: {
  transfer: TransferDetail;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const step = useStep(transfer, 'receive', onClose);
  const open = transfer.lines.filter((l) => hasQty(l.outstanding));
  const [entries, setEntries] = useState<Record<string, Entry>>({});
  const set = (id: string, part: Entry) => {
    step.edited();
    setEntries((all) => ({ ...all, [id]: { ...all[id], ...part } }));
  };
  // a line with quantity 0 did not arrive at all
  const lines = open.flatMap((l) => {
    const e = entries[l.id] ?? {};
    if (e.qty !== undefined && e.qty !== '' && !hasQty(e.qty)) return [];
    return [
      {
        line: l.id,
        ...(e.qty && { qty: e.qty }),
        ...(e.location && { location: e.location }),
        ...(e.status && { status: e.status }),
      },
    ];
  });

  return (
    <Modal
      open
      title={t('transfer.receiveTitle', { number: formatDocNo(transfer.number) })}
      okText={t('transfer.receiveOk')}
      okButtonProps={{ disabled: lines.length === 0 }}
      confirmLoading={step.pending}
      onCancel={onClose}
      onOk={() => step.send({ lines })}
    >
      <p className="muted">{t('transfer.receiveNote')}</p>
      {open.map((l) => (
        <fieldset className="opening-line" key={l.id}>
          <legend>
            {l.item_code} {itemName(l, lang)}
          </legend>
          <div className="muted">
            {t('transfer.onRoad', { qty: formatQty(l.outstanding, lang, l.uom_code) })}
          </div>
          <label htmlFor={`qty-${l.id}`}>{t('transfer.arrived')}</label>
          <QtyField
            uom={l.uom_code}
            id={`qty-${l.id}`}
            placeholder={formatQty(l.outstanding, lang, l.uom_code)}
            value={entries[l.id]?.qty ?? ''}
            onChange={(qty) => set(l.id, { qty })}
          />
          <label htmlFor={`place-${l.id}`}>{t('transfer.putAt')}</label>
          <div>
            <LocationTreeSelect
              id={`place-${l.id}`}
              warehouse={transfer.destination_warehouse}
              placeholder={t('doc.defaultPlace')}
              value={entries[l.id]?.location ?? null}
              onChange={(location) => set(l.id, { location })}
            />
          </div>
          <label htmlFor={`status-${l.id}`}>{t('doc.status')}</label>
          <Select
            id={`status-${l.id}`}
            style={{ width: '100%' }}
            value={entries[l.id]?.status ?? 'AVAILABLE'}
            onChange={(status: string) => set(l.id, { status })}
            options={['AVAILABLE', 'DAMAGED'].map((v) => ({ value: v, label: t(`statuses.${v}`) }))}
          />
        </fieldset>
      ))}
      {step.failure && <Alert type="error" showIcon title={step.failure} />}
    </Modal>
  );
}

/** What did not arrive: send it back or write it off. */
export function ResolveDialog({
  transfer,
  onClose,
}: {
  transfer: TransferDetail;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const can = useCan();
  const step = useStep(transfer, 'resolve-discrepancy', onClose);
  const mayWriteOff = can('inventory.adjustment.post', transfer.destination_warehouse);
  const [action, setAction] = useState<string>(mayWriteOff ? 'WRITE_OFF' : 'RETURN');
  const [remarks, setRemarks] = useState('');

  return (
    <Modal
      open
      title={t('transfer.resolveTitle', { number: formatDocNo(transfer.number) })}
      okText={t('transfer.resolveOk')}
      confirmLoading={step.pending}
      onCancel={onClose}
      onOk={() => step.send({ action, remarks })}
    >
      <ul>
        {transfer.lines
          .filter((l) => hasQty(l.outstanding))
          .map((l) => (
            <li key={l.id}>
              {l.item_code} {itemName(l, lang)}: {formatQty(l.outstanding, lang, l.uom_code)}
            </li>
          ))}
      </ul>
      <Radio.Group
        value={action}
        onChange={(e) => {
          step.edited();
          setAction(e.target.value as string);
        }}
        options={['WRITE_OFF', 'RETURN'].map((v) => ({
          value: v,
          label: t(`transfer.actions.${v}`),
          disabled: v === 'WRITE_OFF' && !mayWriteOff,
        }))}
      />
      <label htmlFor="resolve-remarks">{t('doc.remarks')}</label>
      <Input
        id="resolve-remarks"
        maxLength={1000}
        value={remarks}
        onChange={(e) => {
          step.edited();
          setRemarks(e.target.value);
        }}
      />
      {step.failure && <Alert type="error" showIcon title={step.failure} />}
    </Modal>
  );
}
