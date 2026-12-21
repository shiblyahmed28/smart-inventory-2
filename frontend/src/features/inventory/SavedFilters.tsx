import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Button, Input, Modal, Select, Space } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { updatePreferences } from '@/api/accounts';
import { useMe } from '@/api/me';
import type { Me } from '@/api/me';
import { useActiveOrganizationId } from '@/api/organization';

export type Filters = Record<string, string | undefined>;
interface Saved {
  name: string;
  filters: Filters;
}

/** Named filter sets of one screen, kept in the user's preferences (`saved_filters[screen]`). */
export function SavedFilters({
  screen,
  current,
  onApply,
}: {
  screen: string;
  current: Filters;
  onApply: (filters: Filters) => void;
}) {
  const { t } = useTranslation('inventory');
  const me = useMe();
  const org = useActiveOrganizationId();
  const client = useQueryClient();
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState('');
  const [chosen, setChosen] = useState<string>();
  const all = me.data?.preferences.saved_filters ?? {};
  const saved = Array.isArray(all[screen]) ? (all[screen] as Saved[]) : [];
  const store = useMutation({
    mutationFn: (next: Saved[]) => updatePreferences({ saved_filters: { ...all, [screen]: next } }),
    onSuccess: (preferences) => {
      client.setQueryData<Me>(['me', org], (old) => (old ? { ...old, preferences } : old));
      setNaming(false);
      setName('');
    },
  });
  const save = () => {
    const title = name.trim();
    if (!title) return;
    store.mutate([...saved.filter((s) => s.name !== title), { name: title, filters: current }]);
    setChosen(title);
  };

  return (
    <Space wrap>
      {saved.length > 0 && (
        <Select
          placeholder={t('saved.placeholder')}
          aria-label={t('saved.placeholder')}
          value={chosen}
          style={{ minWidth: 160 }}
          onChange={(v: string) => {
            setChosen(v);
            const hit = saved.find((s) => s.name === v);
            if (hit) onApply(hit.filters);
          }}
          options={saved.map((s) => ({ value: s.name, label: s.name }))}
        />
      )}
      {chosen && saved.some((s) => s.name === chosen) && (
        <Button
          onClick={() => {
            store.mutate(saved.filter((s) => s.name !== chosen));
            setChosen(undefined);
          }}
        >
          {t('saved.remove')}
        </Button>
      )}
      <Button onClick={() => setNaming(true)}>{t('saved.save')}</Button>
      <Modal
        open={naming}
        title={t('saved.save')}
        okText={t('save', { ns: 'common' })}
        cancelText={t('cancel', { ns: 'common' })}
        okButtonProps={{ disabled: !name.trim(), loading: store.isPending }}
        onOk={save}
        onCancel={() => setNaming(false)}
        destroyOnHidden
      >
        <Input
          value={name}
          maxLength={60}
          aria-label={t('saved.name')}
          placeholder={t('saved.name')}
          onChange={(e) => setName(e.target.value)}
          onPressEnter={save}
        />
      </Modal>
    </Space>
  );
}
