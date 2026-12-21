import { Button, Col, Input, Row, Select } from 'antd';
import { useTranslation } from 'react-i18next';
import { useStockQuery } from '@/api/inventory';
import { useDimensions } from '@/api/pools';
import type { Lot, StockRow, Unit } from '@/api/inventory';
import { useAllRows, useRecord } from '@/api/masterdata';
import type { Item, Uom, UomConversion } from '@/api/masterdata';
import type { Page } from '@/api/paged';
import type { DocKind, Status } from '@/api/documents';
import { ItemPicker } from '@/components/ItemPicker';
import { LocationTreeSelect } from '@/components/LocationTreeSelect';
import { QtyInput } from '@/components/QtyInput';
import { formatQty } from '@/i18n/decimal';
import { localizeDigits } from '@/i18n/digits';
import { statusOf, takes } from './lines';
import type { Line } from './lines';

const COST = /^\d{0,14}(\.\d{0,6})?$/;

export const statusName = (s: Pick<Status, 'name_en' | 'name_bn'>, language: string): string =>
  (language === 'bn' && s.name_bn) || s.name_en;

/** The units an item is counted in, with what each is in the base unit. */
function useItemUnits(item: Item | undefined) {
  const uoms = useAllRows<Uom>('uoms', '/api/v1/uoms/').data?.results ?? [];
  const conversions =
    useAllRows<UomConversion>('uom-conversions', '/api/v1/uom-conversions/').data?.results ?? [];
  if (!item) return { units: [], base: '' };
  const ids = [...new Set([item.base_uom, item.purchase_uom, item.issue_uom].filter(Boolean))];
  const units = ids.map((id) => {
    const own = conversions.filter(
      (c) => c.from_uom === id && c.to_uom === item.base_uom && c.is_active,
    );
    const found = own.find((c) => c.item === item.id) ?? own.find((c) => c.item === null);
    return {
      id,
      code: uoms.find((u) => u.id === id)?.code ?? '…',
      factor: id === item.base_uom ? '1' : (found?.factor ?? '1'),
    };
  });
  return { units, base: units.find((u) => u.id === item.base_uom)?.code ?? '' };
}

/** The fields of one document line. What is asked for depends on the document and on how the item is tracked. */
export function LineFields({
  kind,
  line,
  number,
  warehouse,
  statuses,
  error,
  onChange,
  onRemove,
  forTransfer,
}: {
  /** A transfer line: the same fields as an issue, without the note about returning it. */
  forTransfer?: boolean;
  kind: DocKind;
  line: Line;
  number: number;
  warehouse: string | undefined;
  statuses: Status[];
  error?: string;
  onChange: (change: Partial<Line>) => void;
  onRemove?: () => void;
}) {
  const { t, i18n } = useTranslation('inventory');
  const lang = i18n.language;
  const item = useRecord<Item>('items', line.item).data;
  const { units, base } = useItemUnits(item);
  const outgoing = takes(kind, line);
  const status = statusOf(kind, line, statuses);
  const lotTracked = item?.tracking_mode === 'LOT';
  const serialized = item?.tracking_mode === 'SERIALIZED';

  // what the chosen place holds: the available hint, and the lots to pick from
  const stock = useStockQuery<Page<StockRow>>(
    'stock',
    '/api/v1/stock/',
    { item: line.item ?? undefined, location: line.location ?? undefined, page_size: 200 },
    outgoing && Boolean(line.item && line.location),
  );
  const dims = useDimensions();
  const pool = line.pool || dims.defaultPool;
  const grade = line.grade || dims.defaultGrade;
  const held = (stock.data?.results ?? []).filter(
    (r) =>
      r.location === line.location &&
      r.status === status &&
      (!dims.showPool || r.pool === pool) &&
      (!dims.showGrade || r.grade === grade),
  );
  const match = lotTracked ? held.filter((r) => r.lot === line.lot) : held;
  const hint = outgoing && stock.data && match.length <= 1 ? (match[0]?.available ?? '0') : null;

  const lots = useStockQuery<Page<Lot>>(
    'lots',
    '/api/v1/lots/',
    { item: line.item ?? undefined, page_size: 200 },
    lotTracked && kind === 'returns',
  );
  const lotOptions =
    kind === 'returns'
      ? (lots.data?.results ?? []).map((l) => ({ value: l.id, label: l.lot_no }))
      : held.filter((r) => r.lot).map((r) => ({ value: r.lot as string, label: r.lot_no ?? '' }));
  const unitList = useStockQuery<Page<Unit>>(
    'units',
    '/api/v1/units/',
    {
      item: line.item ?? undefined,
      ...(outgoing && { current_location: line.location ?? undefined }),
      page_size: 200,
    },
    serialized && (outgoing || kind === 'returns'),
  );
  const unitOptions = (unitList.data?.results ?? [])
    .filter((u) => (outgoing ? u.in_stock : !u.in_stock))
    .map((u) => ({ value: u.id, label: u.serial_no ? `${u.oid} · ${u.serial_no}` : u.oid }));

  const name = (field: string) => `doc-${line.id}-${field}`;
  const label = (field: string) => <label htmlFor={name(field)}>{t(`doc.${field}`)}</label>;
  const text = (field: 'lot_no' | 'mfg_date' | 'expiry_date' | 'serial_no', type: string) => (
    <Col xs={24} md={8}>
      {label(field)}
      <Input
        id={name(field)}
        type={type}
        maxLength={field === 'serial_no' ? 100 : 60}
        value={line[field]}
        onChange={(e) => onChange({ [field]: e.target.value })}
      />
    </Col>
  );
  const statusSelect = (field: 'status' | 'to_status', value: string, codes?: string[]) => (
    <Col xs={24} md={12} xl={6}>
      {label(field)}
      <Select
        id={name(field)}
        style={{ width: '100%' }}
        value={value || undefined}
        onChange={(v: string) => onChange({ [field]: v, lot: '', unit: '' })}
        options={statuses
          .filter((s) => !codes || codes.includes(s.code))
          .map((s) => ({ value: s.id, label: statusName(s, lang) }))}
      />
    </Col>
  );

  const dimensionSelect = (field: 'pool' | 'grade' | 'to_pool' | 'to_grade') => {
    const rows = field.endsWith('pool') ? dims.pools : dims.grades;
    const moving = field.startsWith('to_');
    return (
      <Col xs={24} md={12} xl={6}>
        {label(field)}
        <Select
          id={name(field)}
          style={{ width: '100%' }}
          allowClear
          placeholder={t(moving ? 'doc.same' : 'doc.defaultDimension')}
          value={line[field] || undefined}
          onChange={(v?: string) =>
            onChange({ [field]: v ?? '', ...(!moving && { lot: '', unit: '' }) })
          }
          options={rows.map((r) => ({ value: r.id, label: statusName(r, lang) }))}
        />
      </Col>
    );
  };

  return (
    <fieldset className="opening-line" data-testid={`doc-line-${number}`}>
      <legend>{t('doc.line', { number: localizeDigits(number, lang) })}</legend>
      <Row gutter={[12, 12]}>
        {kind === 'adjustments' && (
          <Col xs={24} md={6} xl={4}>
            {label('direction')}
            <Select
              id={name('direction')}
              style={{ width: '100%' }}
              value={line.direction}
              onChange={(direction: 'IN' | 'OUT') => onChange({ direction, lot: '', unit: '' })}
              options={(['IN', 'OUT'] as const).map((v) => ({
                value: v,
                label: t(`doc.directions.${v}`),
              }))}
            />
          </Col>
        )}
        <Col xs={24} md={12} xl={8}>
          <label htmlFor={name('item')}>{t('columns.item')}</label>
          <div>
            <ItemPicker
              id={name('item')}
              value={line.item}
              // another item has other units, lots and serial numbers
              onChange={(id) => onChange({ item: id, uom: '', lot: '', lot_no: '', unit: '' })}
            />
          </div>
        </Col>
        <Col xs={24} md={12} xl={6}>
          {label('location')}
          <div>
            <LocationTreeSelect
              id={name('location')}
              warehouse={warehouse}
              withoutSystem={false}
              placeholder={
                kind === 'stock-in' || kind === 'returns' ? t('doc.defaultPlace') : undefined
              }
              value={line.location}
              onChange={(location) => onChange({ location, lot: '', unit: '' })}
            />
          </div>
        </Col>
        <Col xs={24} md={12} xl={6}>
          <label htmlFor={name('qty')}>{t('doc.qty')}</label>
          <QtyInput
            id={name('qty')}
            disabled={!item}
            units={units}
            baseCode={base}
            value={{ qty: line.qty, uom: line.uom || (item?.base_uom ?? '') }}
            onChange={(v) => onChange({ qty: v.qty, uom: v.uom })}
          />
          {hint !== null && (
            <div className="muted" data-testid={`doc-available-${number}`}>
              {t('doc.available', { qty: formatQty(hint, lang, base), uom: base })}
            </div>
          )}
        </Col>
        {dims.showPool && dimensionSelect('pool')}
        {dims.showGrade && dimensionSelect('grade')}
        {kind === 'pool-moves' && dims.showPool && dimensionSelect('to_pool')}
        {kind === 'pool-moves' && dims.showGrade && dimensionSelect('to_grade')}
        {kind === 'pool-moves' && statusSelect('status', status)}
        {kind === 'returns' && statusSelect('status', status, ['RETURNED', 'QUARANTINED'])}
        {kind === 'adjustments' && statusSelect('status', status)}
        {kind === 'status-changes' && statusSelect('status', status)}
        {kind === 'status-changes' && statusSelect('to_status', line.to_status)}
        {!outgoing && kind !== 'returns' && (
          <Col xs={24} md={12} xl={4}>
            {label('unit_cost')}
            <Input
              id={name('unit_cost')}
              inputMode="decimal"
              placeholder={item?.standard_cost ?? undefined}
              value={line.unit_cost}
              onChange={(e) => COST.test(e.target.value) && onChange({ unit_cost: e.target.value })}
            />
          </Col>
        )}
        {lotTracked && (outgoing || kind === 'returns') && (
          <Col xs={24} md={12} xl={6}>
            {label('lot')}
            <Select
              id={name('lot')}
              style={{ width: '100%' }}
              value={line.lot || undefined}
              onChange={(lot: string) => onChange({ lot })}
              options={lotOptions}
              notFoundContent={t('doc.noLot')}
            />
          </Col>
        )}
        {lotTracked && !outgoing && kind !== 'returns' && (
          <>
            {text('lot_no', 'text')}
            {text('mfg_date', 'date')}
            {text('expiry_date', 'date')}
          </>
        )}
        {serialized && (outgoing || kind === 'returns') && (
          <Col xs={24} md={12} xl={6}>
            {label('unit')}
            <Select
              id={name('unit')}
              style={{ width: '100%' }}
              showSearch
              optionFilterProp="label"
              value={line.unit || undefined}
              onChange={(unit: string) => onChange({ unit })}
              options={unitOptions}
              notFoundContent={t('doc.noUnit')}
            />
          </Col>
        )}
        {serialized && !outgoing && kind !== 'returns' && text('serial_no', 'text')}
      </Row>
      {item?.is_returnable && kind === 'stock-out' && !forTransfer && (
        <div className="muted">{t('doc.returnable')}</div>
      )}
      {error && (
        <div role="alert" className="opening-error">
          {error}
        </div>
      )}
      {onRemove && (
        <Button size="small" onClick={onRemove}>
          {t('doc.remove')}
        </Button>
      )}
    </fieldset>
  );
}
