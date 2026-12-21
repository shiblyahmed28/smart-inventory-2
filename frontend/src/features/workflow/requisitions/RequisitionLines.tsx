import { Button, Table, Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { RequisitionDetail, RequisitionLine } from '@/api/requisitions';
import { formatQty } from '@/i18n/decimal';
import { itemName } from '../../inventory/common';
import { amount, BADGE_COLORS, entitlementOf } from './common';
import type { Act } from './common';
import { QtyField } from '@/components/QtyField';

/** The items, what the rules say about them, and for an approver what is to be approved. */
export function Lines({
  requisition,
  act,
  working,
}: {
  requisition: RequisitionDetail;
  act: Act;
  working: boolean;
}) {
  const { t, i18n } = useTranslation('workflow');
  const lang = i18n.language;
  const [changed, setChanged] = useState<Record<string, string>>({});
  const decided = !['DRAFT', 'PENDING_APPROVAL'].includes(requisition.state);
  const trimmed = (value: string) => value.replace(/\.?0+$/, '') || '0';

  const columns: TableColumnsType<RequisitionLine> = [
    {
      title: t('req.item'),
      key: 'item',
      render: (_, l) => (
        <>
          <span className="mono">{l.item_code}</span> {itemName(l, lang)}
          {l.purpose && <div className="muted">{l.purpose}</div>}
        </>
      ),
    },
    {
      title: t('req.asked'),
      key: 'asked',
      align: 'right',
      render: (_, l) => amount(l.qty, lang, l.uom_code),
    },
    {
      title: t('req.available'),
      key: 'available',
      align: 'right',
      render: (_, l) => amount(l.available, lang, l.base_uom_code),
    },
    {
      title: t('req.entitlement'),
      key: 'entitlement',
      render: (_, l) => {
        const kind = entitlementOf(l);
        if (kind === 'none') return '—';
        const hit = l.entitlement.find((h) => h.over) ?? l.entitlement[0]!;
        return (
          <>
            <Tag color={BADGE_COLORS[kind]}>{t(`req.badge.${kind}`)}</Tag>
            <div className="muted">
              {t('req.used', {
                used: formatQty(hit.used, lang, l.base_uom_code),
                allowed: formatQty(hit.allowed, lang, l.base_uom_code),
                period: t(`req.periods.${hit.period}`),
              })}
            </div>
          </>
        );
      },
    },
    {
      title: t('req.approved'),
      key: 'approved',
      align: 'right',
      render: (_, l) =>
        requisition.may_adjust ? (
          <QtyField
            uom={l.base_uom_code}
            aria-label={t('req.approveQty', { item: l.item_code })}
            style={{ width: 110 }}
            suffix={l.base_uom_code}
            value={changed[l.id] ?? trimmed(l.approved_base_qty)}
            onChange={(qty) => setChanged((all) => ({ ...all, [l.id]: qty }))}
          />
        ) : decided || requisition.state === 'PENDING_APPROVAL' ? (
          amount(l.approved_base_qty, lang, l.base_uom_code)
        ) : (
          '—'
        ),
    },
    {
      title: t('req.issued'),
      key: 'issued',
      align: 'right',
      render: (_, l) => amount(l.issued_base_qty, lang, l.base_uom_code),
    },
  ];
  const edits = Object.entries(changed).filter(([, qty]) => qty !== '');

  return (
    <div className="card stack">
      <Table<RequisitionLine>
        aria-label={t('req.items')}
        size="small"
        rowKey="id"
        columns={columns}
        dataSource={requisition.lines}
        pagination={false}
        scroll={{ x: 'max-content' }}
      />
      {requisition.may_adjust && (
        <div>
          <Button
            disabled={edits.length === 0}
            loading={working}
            onClick={() =>
              act(
                {
                  step: 'quantities',
                  body: { lines: edits.map(([line, qty]) => ({ line, qty })) },
                },
                'req.done.quantities',
              )
            }
          >
            {t('req.saveQuantities')}
          </Button>
          <div className="muted">{t('req.quantitiesNote')}</div>
        </div>
      )}
    </div>
  );
}
