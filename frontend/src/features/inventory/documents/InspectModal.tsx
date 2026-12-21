import { formatDocNo } from '@/i18n/digits';
import { Alert, Modal, Select } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useDocumentActions } from '@/api/documents';
import type { DocumentDetail } from '@/api/documents';
import { useIdempotencyKey } from '@/api/idempotency';
import { formatQty } from '@/i18n/decimal';
import { itemName } from '../common';
import { failureOf } from './DocumentForm';
import { QtyField } from '@/components/QtyField';

const DECISIONS = ['AVAILABLE', 'DAMAGED', 'SCRAP_PENDING'] as const;
/** Decide what becomes of returned stock that still waits. An empty quantity means all that is left. */
export function InspectModal({
  document,
  onClose,
}: {
  document: DocumentDetail;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const { inspect } = useDocumentActions('returns');
  const idempotency = useIdempotencyKey();
  const waiting = document.lines.filter((l) => l.waiting && /[1-9]/.test(l.waiting));
  const [chosen, setChosen] = useState<Record<string, { decision?: string; qty?: string }>>({});
  const [failure, setFailure] = useState<string>();

  const set = (id: string, part: { decision?: string; qty?: string }) => {
    idempotency.renew();
    setFailure(undefined);
    setChosen((all) => ({ ...all, [id]: { ...all[id], ...part } }));
  };
  const lines = waiting.flatMap((l) => {
    const c = chosen[l.id];
    return c?.decision ? [{ line: l.id, decision: c.decision, ...(c.qty && { qty: c.qty }) }] : [];
  });

  return (
    <Modal
      open
      title={t('inspect.title', { number: formatDocNo(document.number) })}
      okText={t('inspect.ok')}
      okButtonProps={{ disabled: lines.length === 0 }}
      confirmLoading={inspect.isPending}
      onCancel={onClose}
      onOk={() =>
        inspect.mutate(
          { id: document.id, lines, key: idempotency.key() },
          {
            onSuccess: onClose,
            onError: (error) => {
              idempotency.renew();
              setFailure(failureOf(error, lang).text);
            },
          },
        )
      }
    >
      <p className="muted">{t('inspect.note')}</p>
      {waiting.map((l) => (
        <fieldset className="opening-line" key={l.id}>
          <legend>
            {l.item_code} {itemName(l, lang)}
          </legend>
          <div className="muted">
            {t('inspect.waiting', { qty: formatQty(l.waiting as string, lang, l.uom_code) })}
          </div>
          <label htmlFor={`decision-${l.id}`}>{t('inspect.decision')}</label>
          <Select
            id={`decision-${l.id}`}
            style={{ width: '100%' }}
            allowClear
            value={chosen[l.id]?.decision}
            onChange={(decision: string | undefined) => set(l.id, { decision })}
            options={DECISIONS.map((d) => ({ value: d, label: t(`statuses.${d}`) }))}
          />
          <label htmlFor={`qty-${l.id}`}>{t('inspect.qty')}</label>
          <QtyField
            uom={l.uom_code}
            id={`qty-${l.id}`}
            placeholder={formatQty(l.waiting as string, lang, l.uom_code)}
            value={chosen[l.id]?.qty ?? ''}
            onChange={(qty) => set(l.id, { qty })}
          />
        </fieldset>
      ))}
      {failure && <Alert type="error" showIcon title={failure} />}
    </Modal>
  );
}
