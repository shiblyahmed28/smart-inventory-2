import { App, Button, Select, Space } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '@/api/client';
import { errorText } from '@/api/errors';
import { useStockQuery } from '@/api/inventory';
import { localName } from '@/api/masterdata';
import { useDimensions } from '@/api/pools';
import { useCan } from '@/auth/useCan';

/** Which pools an item may be held in (CR-101). None chosen: any. */
export function ItemPoolsTab({ itemId }: { itemId: string }) {
  const { t, i18n } = useTranslation('inventory');
  const { message } = App.useApp();
  const client = useQueryClient();
  const canManage = useCan()('inventory.pool.manage');
  const { pools } = useDimensions();
  const saved = useStockQuery<{ pools: string[] }>('item-pools', `/api/v1/items/${itemId}/pools/`);
  const [chosen, setChosen] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    try {
      await apiFetch(`/api/v1/items/${itemId}/pools/`, {
        method: 'PUT',
        body: { pools: chosen },
      });
      await client.invalidateQueries({ queryKey: ['item-pools'] });
      setChosen(null);
      message.success(t('itemPools.saved'));
    } catch (error) {
      message.error(errorText(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Space orientation="vertical" style={{ width: '100%' }}>
      <div className="muted">{t('itemPools.note')}</div>
      <Select
        mode="multiple"
        aria-label={t('itemPools.label')}
        style={{ width: '100%', maxWidth: 520 }}
        disabled={!canManage}
        loading={saved.isLoading}
        placeholder={t('itemPools.all')}
        value={chosen ?? saved.data?.pools ?? []}
        onChange={setChosen}
        options={pools.map((p) => ({ value: p.id, label: localName(p, i18n.language) }))}
      />
      {canManage && (
        <Button type="primary" disabled={chosen === null} loading={busy} onClick={save}>
          {t('save', { ns: 'common' })}
        </Button>
      )}
    </Space>
  );
}
