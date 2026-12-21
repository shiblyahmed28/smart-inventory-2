import { Button, Select, Space } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSlots } from '@/api/requisitions';
import type { RequisitionDetail } from '@/api/requisitions';
import { formatDateTime } from '@/components/datetime';
import { ErrorState } from '@/components/states';
import type { Act } from './common';

export function Collection({
  requisition,
  mine,
  store,
  act,
}: {
  requisition: RequisitionDetail;
  mine: boolean;
  store: boolean;
  act: Act;
}) {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const slots = useSlots(requisition.warehouse);
  const [chosen, setChosen] = useState<string>();
  const when = (s: { starts_at: string; ends_at: string }) =>
    `${formatDateTime(s.starts_at, lang)} – ${formatDateTime(s.ends_at, lang)}`;
  const { slot } = requisition;

  return (
    <section className="card stack" aria-label={t('req.collection')}>
      <h3>{t('req.collection')}</h3>
      <div>{slot ? t('req.slotChosen', { when: when(slot) }) : t('req.noSlot')}</div>
      {(mine || store) &&
        (slots.isError ? (
          <ErrorState title={t('req.loadError')} onRetry={() => void slots.refetch()} />
        ) : slots.data && slots.data.results.length === 0 ? (
          <div className="muted">{t('req.noSlots')}</div>
        ) : (
          <Space wrap>
            <Select
              aria-label={t('req.chooseSlot')}
              placeholder={t('req.chooseSlot')}
              style={{ minWidth: 260 }}
              loading={slots.isLoading}
              value={chosen}
              onChange={setChosen}
              options={slots.data?.results.map((s) => ({
                value: s.id,
                label: when(s),
                disabled: (s.taken ?? 0) >= s.capacity && s.id !== slot?.id,
              }))}
            />
            <Button
              disabled={!chosen}
              onClick={() => act({ step: 'slot', body: { slot: chosen! } }, 'req.done.slot')}
            >
              {t('req.setSlot')}
            </Button>
          </Space>
        ))}
    </section>
  );
}
