import { errorText } from '@/api/errors';
import { Button, Switch, Tag, App as AntApp } from 'antd';
import type { TableColumnsType } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useChainActions } from '@/api/approvals';
import type { Chain } from '@/api/approvals';
import { newIdempotencyKey } from '@/api/idempotency';
import { usePagedList } from '@/api/paged';
import { DataTable } from '@/components/DataTable';
import { PageHead } from '@/components/PageHead';
import { useListState } from '@/components/useListState';
import { localizeDigits } from '@/i18n/digits';
import { ChainModal } from './ChainModal';
import { PreviewCard } from './PreviewCard';

/** Who approves what: the chains, and a way to try them on a sample document. */
export default function ChainsPage() {
  const { t, i18n } = useTranslation('workflow');
  const { message } = AntApp.useApp();
  const lang = i18n.language;
  const list = useListState({});
  const chains = usePagedList<Chain>(
    'approval-workflows',
    '/api/v1/approval-workflows/',
    list.params,
  );
  const actions = useChainActions();
  const [dialog, setDialog] = useState<{ chain: Chain | null }>();
  const name = (c: Chain) => (lang === 'bn' && c.name_bn) || c.name_en;

  const columns: TableColumnsType<Chain> = [
    { title: t('chains.name'), key: 'name', render: (_, c) => name(c) },
    {
      title: t('chains.type'),
      key: 'document_type',
      sorter: true,
      render: (_, c) => t(`types.${c.document_type}`),
    },
    {
      title: t('chains.priority'),
      key: 'priority',
      sorter: true,
      render: (_, c) => localizeDigits(c.priority, lang),
    },
    {
      title: t('chains.conditions'),
      key: 'conditions',
      render: (_, c) => {
        const keys = Object.keys(c.conditions);
        return keys.length
          ? keys.map((key) => <Tag key={key}>{t(`conditions.${key}`)}</Tag>)
          : t('chains.always');
      },
    },
    {
      title: t('chains.steps'),
      key: 'steps',
      render: (_, c) => localizeDigits(c.steps.length, lang),
    },
    {
      title: t('chains.on'),
      key: 'is_active',
      render: (_, c) => (
        <Switch
          size="small"
          aria-label={t('chains.switch', { name: name(c) })}
          checked={c.is_active}
          onChange={(active) =>
            actions.setActive.mutate(
              { id: c.id, active, key: newIdempotencyKey() },
              { onError: (error) => void message.error(errorText(error)) },
            )
          }
        />
      ),
    },
    {
      title: '',
      key: 'actions',
      render: (_, c) => (
        <Button size="small" onClick={() => setDialog({ chain: c })}>
          {t('edit', { ns: 'common' })}
        </Button>
      ),
    },
  ];

  return (
    <>
      <PageHead
        title={t('chains.title')}
        note={t('chains.note')}
        actions={
          <Button type="primary" onClick={() => setDialog({ chain: null })}>
            {t('chains.add')}
          </Button>
        }
      />
      <div className="card">
        <DataTable<Chain>
          caption={t('chains.title')}
          rowKey={(c) => c.id}
          columns={columns}
          rows={chains.data?.results}
          total={chains.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={chains.isLoading || chains.isFetching}
          error={chains.error}
          onRetry={() => void chains.refetch()}
          emptyTitle={t('chains.emptyTitle')}
          emptyText={t('chains.emptyText')}
        />
      </div>
      <PreviewCard />
      {dialog && <ChainModal chain={dialog.chain} onClose={() => setDialog(undefined)} />}
    </>
  );
}
export { ChainsPage as Component };
