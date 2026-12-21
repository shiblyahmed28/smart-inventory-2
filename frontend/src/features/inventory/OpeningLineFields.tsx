import { Button, Col, Input, Row, Select } from 'antd';
import { useTranslation } from 'react-i18next';
import { useAllRows, useRecord } from '@/api/masterdata';
import type { Item, Uom, UomConversion } from '@/api/masterdata';
import { localName } from '@/api/masterdata';
import { useDimensions } from '@/api/pools';
import { ItemPicker } from '@/components/ItemPicker';
import { LocationTreeSelect } from '@/components/LocationTreeSelect';
import { QtyInput } from '@/components/QtyInput';

export interface Line {
  id: string;
  item: string | null;
  location: string | null;
  qty: string;
  uom: string;
  unit_cost: string;
  lot_no: string;
  mfg_date: string;
  expiry_date: string;
  serial_no: string;
  pool: string;
  grade: string;
}

export const emptyLine = (): Line => ({
  id: crypto.randomUUID(),
  item: null,
  location: null,
  qty: '',
  uom: '',
  unit_cost: '',
  lot_no: '',
  mfg_date: '',
  expiry_date: '',
  serial_no: '',
  pool: '',
  grade: '',
});

const COST = /^\d{0,14}(\.\d{0,6})?$/;

/** The fields of one line of the opening grid. What is asked for depends on how the item is tracked. */
export function OpeningLineFields({
  line,
  number,
  warehouse,
  error,
  onChange,
  onRemove,
}: {
  line: Line;
  number: number;
  warehouse: string | undefined;
  error?: string;
  onChange: (change: Partial<Line>) => void;
  onRemove?: () => void;
}) {
  const { t, i18n } = useTranslation('inventory');
  const dims = useDimensions();
  const item = useRecord<Item>('items', line.item).data;
  const uoms = useAllRows<Uom>('uoms', '/api/v1/uoms/').data?.results ?? [];
  const conversions =
    useAllRows<UomConversion>('uom-conversions', '/api/v1/uom-conversions/').data?.results ?? [];

  const units = item
    ? [...new Set([item.base_uom, item.purchase_uom, item.issue_uom].filter(Boolean))].map((id) => {
        const own = conversions.filter(
          (c) => c.from_uom === id && c.to_uom === item.base_uom && c.is_active,
        );
        const found = own.find((c) => c.item === item.id) ?? own.find((c) => c.item === null);
        return {
          id,
          code: uoms.find((u) => u.id === id)?.code ?? '…',
          factor: id === item.base_uom ? '1' : (found?.factor ?? '1'),
        };
      })
    : [];
  const base = units.find((u) => u.id === item?.base_uom)?.code ?? '';
  const name = (field: string) => `opening-${line.id}-${field}`;
  const text = (field: keyof Line, type = 'text', maxLength?: number) => (
    <>
      <label htmlFor={name(field)}>{t(`openingStock.${field}`)}</label>
      <Input
        id={name(field)}
        type={type}
        maxLength={maxLength}
        value={line[field] ?? ''}
        onChange={(e) => onChange({ [field]: e.target.value })}
      />
    </>
  );

  return (
    <fieldset className="opening-line" data-testid={`opening-line-${number}`}>
      <legend>{t('openingStock.line', { number })}</legend>
      <Row gutter={[12, 12]}>
        <Col xs={24} md={12} xl={8}>
          <label htmlFor={name('item')}>{t('columns.item')}</label>
          <div>
            <ItemPicker
              id={name('item')}
              value={line.item}
              // another item has other units, lots and serial numbers
              onChange={(id) =>
                onChange({ item: id, uom: '', lot_no: '', mfg_date: '', expiry_date: '' })
              }
            />
          </div>
        </Col>
        <Col xs={24} md={12} xl={6}>
          <label htmlFor={name('location')}>{t('openingStock.location')}</label>
          <div>
            <LocationTreeSelect
              id={name('location')}
              warehouse={warehouse}
              value={line.location}
              onChange={(location) => onChange({ location })}
            />
          </div>
        </Col>
        <Col xs={24} md={12} xl={6}>
          <label htmlFor={name('qty')}>{t('openingStock.qty')}</label>
          <QtyInput
            id={name('qty')}
            disabled={!item}
            units={units}
            baseCode={base}
            value={{ qty: line.qty, uom: line.uom || (item?.base_uom ?? '') }}
            onChange={(v) => onChange({ qty: v.qty, uom: v.uom })}
          />
        </Col>
        <Col xs={24} md={12} xl={4}>
          <label htmlFor={name('unit_cost')}>{t('openingStock.unit_cost')}</label>
          <Input
            id={name('unit_cost')}
            inputMode="decimal"
            placeholder={item?.standard_cost ?? undefined}
            value={line.unit_cost}
            onChange={(e) => COST.test(e.target.value) && onChange({ unit_cost: e.target.value })}
          />
        </Col>
        {(['pool', 'grade'] as const).map(
          (field) =>
            (field === 'pool' ? dims.showPool : dims.showGrade) && (
              <Col key={field} xs={24} md={12} xl={6}>
                <label htmlFor={name(field)}>{t(`doc.${field}`)}</label>
                <Select
                  id={name(field)}
                  allowClear
                  style={{ width: '100%' }}
                  placeholder={t('doc.defaultDimension')}
                  value={line[field] || undefined}
                  onChange={(v?: string) => onChange({ [field]: v ?? '' })}
                  options={(field === 'pool' ? dims.pools : dims.grades).map((r) => ({
                    value: r.id,
                    label: localName(r, i18n.language),
                  }))}
                />
              </Col>
            ),
        )}
        {item?.tracking_mode === 'LOT' && (
          <>
            <Col xs={24} md={8}>
              {text('lot_no', 'text', 60)}
            </Col>
            <Col xs={24} md={8}>
              {text('mfg_date', 'date')}
            </Col>
            <Col xs={24} md={8}>
              {text('expiry_date', 'date')}
            </Col>
          </>
        )}
        {item?.tracking_mode === 'SERIALIZED' && (
          <Col xs={24} md={12}>
            {text('serial_no', 'text', 100)}
          </Col>
        )}
      </Row>
      {error && (
        <div role="alert" className="opening-error">
          {error}
        </div>
      )}
      {onRemove && (
        <Button size="small" onClick={onRemove}>
          {t('openingStock.remove')}
        </Button>
      )}
    </fieldset>
  );
}
