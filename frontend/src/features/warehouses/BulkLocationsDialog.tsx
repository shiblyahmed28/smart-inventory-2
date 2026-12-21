import { Alert, Button, Checkbox, Input, InputNumber, Modal, Radio, Space } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useLocationActions, useLocationLevels } from '@/api/warehouses';
import type { BulkLevel, BulkResult, Warehouse } from '@/api/warehouses';
import { ApiError } from '@/api/errors';
import { LocationTreeSelect } from '@/components/LocationTreeSelect';
import { localizeDigits } from '@/i18n/digits';

interface Row {
  mode: 'range' | 'list';
  prefix: string;
  start: number | null;
  end: number | null;
  width: number | null;
  codes: string;
}
const newRow = (): Row => ({ mode: 'range', prefix: '', start: 1, end: 10, width: 0, codes: '' });
const MAX_LEVELS = 10;
const SAMPLE = 8;

const toLevel = (row: Row): BulkLevel =>
  row.mode === 'list'
    ? {
        codes: row.codes
          .split(/[\s,;]+/)
          .map((c) => c.trim())
          .filter(Boolean),
      }
    : {
        prefix: row.prefix.trim(),
        start: row.start ?? undefined,
        end: row.end ?? undefined,
        width: row.width ?? 0,
      };

/** Add many locations in one go: one entry per level of the tree, each a numbered range (R1–R10) or a list of
 * codes, made under every place of the entry above. Check first (nothing is written), then create; the server
 * writes all or nothing. */
export function BulkLocationsDialog({
  warehouse,
  parent: initialParent,
  onClose,
}: {
  warehouse: Warehouse;
  parent: string | null;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('warehouses');
  const [parent, setParent] = useState<string | null>(initialParent);
  const [rows, setRows] = useState<Row[]>([newRow()]);
  const [skipExisting, setSkipExisting] = useState(false);
  const [result, setResult] = useState<BulkResult | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const levels = useLocationLevels(warehouse.id);
  const actions = useLocationActions();
  const busy = actions.bulk.isPending;
  const digits = (n: number) => localizeDigits(n, i18n.language);

  const change = (index: number, patch: Partial<Row>) => {
    setResult(null);
    setRows((all) => all.map((r, i) => (i === index ? { ...r, ...patch } : r)));
  };
  const levelName = (index: number) => {
    // the first entry sits one level below the chosen parent; it has no parent chosen -> top level
    const l = levels.data?.find((x) => x.depth === index + 1);
    return l ? (i18n.language === 'bn' && l.name_bn) || l.name_en : '';
  };

  const send = async (preview: boolean) => {
    setProblem(null);
    try {
      const out = await actions.bulk.mutateAsync({
        warehouse: warehouse.id,
        parent,
        levels: rows.map(toLevel),
        skip_existing: skipExisting,
        preview,
      });
      setResult(out);
      if (!preview) setDone(out);
    } catch (error) {
      setResult(null);
      setProblem(error instanceof ApiError ? error.localized() : t('locations.failed'));
    }
  };
  const [done, setDone] = useState<BulkResult | null>(null);

  if (done)
    return (
      <Modal
        open
        title={t('bulk.title')}
        onCancel={onClose}
        footer={
          <Button type="primary" onClick={onClose}>
            {t('close', { ns: 'common' })}
          </Button>
        }
      >
        <Alert
          type="success"
          showIcon
          role="status"
          title={t('bulk.created', { count: done.count, n: digits(done.count) })}
          description={
            done.existing
              ? t('bulk.skipped', { count: done.existing, n: digits(done.existing) })
              : undefined
          }
        />
      </Modal>
    );

  return (
    <Modal
      open
      width={680}
      title={t('bulk.title')}
      onCancel={onClose}
      destroyOnHidden
      footer={
        <Space wrap>
          <Button onClick={onClose}>{t('cancel', { ns: 'common' })}</Button>
          <Button onClick={() => void send(true)} loading={busy} disabled={busy}>
            {t('bulk.check')}
          </Button>
          <Button type="primary" onClick={() => void send(false)} loading={busy} disabled={busy}>
            {t('bulk.create')}
          </Button>
        </Space>
      }
    >
      <p className="muted">{t('bulk.note')}</p>
      <div style={{ marginBottom: 12 }}>
        <label htmlFor="bulk-parent" style={{ display: 'block' }}>
          {t('bulk.parent')}
        </label>
        <LocationTreeSelect
          id="bulk-parent"
          warehouse={warehouse.id}
          value={parent}
          onChange={(v) => {
            setResult(null);
            setParent(v);
          }}
          placeholder={t('bulk.topLevel')}
        />
      </div>
      {rows.map((row, index) => (
        <div className="card" key={index} style={{ marginBottom: 8 }}>
          <Space wrap align="start" style={{ width: '100%' }}>
            <b>{t('bulk.entry', { n: digits(index + 1), level: levelName(index) })}</b>
            <Radio.Group
              value={row.mode}
              onChange={(e) => change(index, { mode: e.target.value as Row['mode'] })}
              options={[
                { value: 'range', label: t('bulk.range') },
                { value: 'list', label: t('bulk.list') },
              ]}
              optionType="button"
              size="small"
              aria-label={t('bulk.mode')}
            />
            {rows.length > 1 && (
              <Button
                size="small"
                danger
                onClick={() => {
                  setResult(null);
                  setRows((all) => all.filter((_, i) => i !== index));
                }}
              >
                {t('bulk.remove')}
              </Button>
            )}
          </Space>
          {row.mode === 'range' ? (
            <div className="form-grid" style={{ marginTop: 8 }}>
              <label>
                {t('bulk.prefix')}
                <Input
                  value={row.prefix}
                  maxLength={19}
                  onChange={(e) => change(index, { prefix: e.target.value })}
                />
              </label>
              <label>
                {t('bulk.width')}
                <InputNumber
                  min={0}
                  max={10}
                  value={row.width}
                  onChange={(v) => change(index, { width: v })}
                  style={{ width: '100%' }}
                />
              </label>
              <label>
                {t('bulk.start')}
                <InputNumber
                  value={row.start}
                  onChange={(v) => change(index, { start: v })}
                  style={{ width: '100%' }}
                />
              </label>
              <label>
                {t('bulk.end')}
                <InputNumber
                  value={row.end}
                  onChange={(v) => change(index, { end: v })}
                  style={{ width: '100%' }}
                />
              </label>
            </div>
          ) : (
            <label style={{ display: 'block', marginTop: 8 }}>
              {t('bulk.codes')}
              <Input.TextArea
                rows={2}
                value={row.codes}
                onChange={(e) => change(index, { codes: e.target.value })}
                placeholder={t('bulk.codesHint')}
              />
            </label>
          )}
        </div>
      ))}
      <Space wrap style={{ marginBottom: 12 }}>
        <Button
          size="small"
          disabled={rows.length >= MAX_LEVELS}
          onClick={() => {
            setResult(null);
            setRows((all) => [...all, newRow()]);
          }}
        >
          {t('bulk.addEntry')}
        </Button>
        <Checkbox
          checked={skipExisting}
          onChange={(e) => {
            setResult(null);
            setSkipExisting(e.target.checked);
          }}
        >
          {t('bulk.skipExisting')}
        </Checkbox>
      </Space>
      {problem && <Alert type="error" showIcon title={problem} style={{ marginBottom: 8 }} />}
      {result?.preview && (
        <Alert
          type="info"
          showIcon
          role="status"
          // a check writes nothing, so `count` is 0: what would be made is every code minus those that exist
          title={t('bulk.preview', {
            count: Math.max(result.full_codes.length - result.existing, 0),
            n: digits(Math.max(result.full_codes.length - result.existing, 0)),
          })}
          description={
            <div>
              {result.existing > 0 && (
                <div>
                  {t('bulk.existing', { count: result.existing, n: digits(result.existing) })}
                </div>
              )}
              <div className="mono">
                {result.full_codes.slice(0, SAMPLE).join(', ')}
                {result.full_codes.length > SAMPLE ? ' …' : ''}
              </div>
            </div>
          }
        />
      )}
    </Modal>
  );
}
