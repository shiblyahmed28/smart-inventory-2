import { Alert, Button, Input, Space } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { ApiError } from '@/api/errors';
import { useMe } from '@/api/me';
import { useLocationLevels, useSaveLevels } from '@/api/warehouses';
import { useCan } from '@/auth/useCan';
import { PageHead } from '@/components/PageHead';
import { WarehousePicker } from '@/components/WarehousePicker';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { localizeDigits } from '@/i18n/digits';

interface Row {
  name_en: string;
  name_bn: string;
  in_use: boolean;
}
const MAX = 10;
interface Message {
  kind: 'success' | 'error';
  text: string;
}

/** The names of the levels of the location tree (Zone, Aisle, Rack, Shelf, Bin by default): one set for the whole
 * organization, and optionally an own set per warehouse. A level that locations already use cannot be removed. */
export default function LevelsPage() {
  const { t } = useTranslation('warehouses');
  const [warehouse, setWarehouse] = useState<string | null>(null);
  const levels = useLocationLevels(warehouse);
  // kept here: saving refreshes the set, which starts a fresh editor
  const [message, setMessage] = useState<Message | null>(null);

  let body;
  if (levels.isLoading) body = <LoadingState />;
  else if (levels.isError)
    body = (
      <ErrorState
        title={t('levels.errorTitle')}
        text={t('levels.errorText')}
        onRetry={() => void levels.refetch()}
      />
    );
  else
    body = (
      <LevelsEditor
        // a fresh editor whenever another set (or a saved one) arrives
        key={`${warehouse ?? 'organization'}:${JSON.stringify(levels.data)}`}
        warehouse={warehouse}
        onMessage={setMessage}
        initial={(levels.data ?? []).map((l) => ({
          name_en: l.name_en,
          name_bn: l.name_bn,
          in_use: l.in_use,
        }))}
      />
    );

  return (
    <>
      <PageHead
        title={t('levels.title')}
        note={t('levels.note')}
        actions={
          <Link to="/warehouses">
            <Button>{t('detail.back')}</Button>
          </Link>
        }
      />
      <div className="card">
        <div style={{ maxWidth: 420, marginBottom: 12 }}>
          <label htmlFor="levels-wh" style={{ display: 'block' }}>
            {t('levels.forWarehouse')}
          </label>
          <WarehousePicker
            id="levels-wh"
            value={warehouse}
            onChange={
              ((v: string | null) => {
                setMessage(null);
                setWarehouse(v);
              }) as never
            }
            placeholder={t('levels.organization')}
          />
        </div>
        {message && (
          <Alert
            type={message.kind}
            showIcon
            title={message.text}
            role="status"
            style={{ marginBottom: 12 }}
          />
        )}
        {body}
      </div>
    </>
  );
}
export { LevelsPage as Component };

function LevelsEditor({
  warehouse,
  initial,
  onMessage,
}: {
  warehouse: string | null;
  initial: Row[];
  onMessage: (message: Message | null) => void;
}) {
  const { t, i18n } = useTranslation('warehouses');
  const me = useMe();
  const can = useCan();
  const save = useSaveLevels();
  const [rows, setRows] = useState<Row[]>(initial);
  // the organization's set needs the permission organization-wide; a warehouse's, in that warehouse
  const canEdit = warehouse
    ? can('warehouses.location.manage', warehouse)
    : Boolean(
        me.data?.is_super_admin ||
        me.data?.permissions.find((p) => p.code === 'warehouses.location.manage')?.everything,
      );

  const change = (index: number, patch: Partial<Row>) =>
    setRows((all) => all.map((r, i) => (i === index ? { ...r, ...patch } : r)));
  const valid = rows.length > 0 && rows.every((r) => r.name_en.trim());

  const submit = async (levelsToSave: Row[]) => {
    onMessage(null);
    try {
      await save.mutateAsync({
        warehouse,
        levels: levelsToSave.map((r) => ({ name_en: r.name_en.trim(), name_bn: r.name_bn.trim() })),
      });
      onMessage({ kind: 'success', text: t('levels.saved') });
    } catch (error) {
      onMessage({
        kind: 'error',
        text: error instanceof ApiError ? error.localized() : t('locations.failed'),
      });
    }
  };

  return (
    <>
      {rows.length === 0 && (
        <EmptyState title={t('levels.emptyTitle')} text={t('levels.emptyText')} />
      )}
      {rows.map((row, index) => (
        <Space key={index} wrap align="start" style={{ display: 'flex', marginBottom: 8 }}>
          <span className="chip" aria-hidden>
            {localizeDigits(index + 1, i18n.language)}
          </span>
          <Input
            aria-label={t('levels.nameEn', { n: index + 1 })}
            placeholder={t('form.nameEn')}
            value={row.name_en}
            maxLength={60}
            disabled={!canEdit}
            onChange={(e) => change(index, { name_en: e.target.value })}
          />
          <Input
            aria-label={t('levels.nameBn', { n: index + 1 })}
            placeholder={t('form.nameBn')}
            value={row.name_bn}
            maxLength={60}
            disabled={!canEdit}
            onChange={(e) => change(index, { name_bn: e.target.value })}
          />
          {canEdit && (
            <Button
              size="small"
              danger
              disabled={row.in_use || index !== rows.length - 1}
              title={row.in_use ? t('levels.inUse') : undefined}
              onClick={() => setRows((all) => all.slice(0, -1))}
            >
              {t('levels.remove')}
            </Button>
          )}
        </Space>
      ))}
      {canEdit && (
        <Space wrap>
          <Button
            disabled={rows.length >= MAX}
            onClick={() => setRows((all) => [...all, { name_en: '', name_bn: '', in_use: false }])}
          >
            {t('levels.add')}
          </Button>
          <Button
            type="primary"
            disabled={!valid}
            loading={save.isPending}
            onClick={() => void submit(rows)}
          >
            {t('save', { ns: 'common' })}
          </Button>
          {warehouse && (
            <Button onClick={() => void submit([])} loading={save.isPending}>
              {t('levels.useOrganization')}
            </Button>
          )}
        </Space>
      )}
    </>
  );
}
