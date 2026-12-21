import { useTranslation } from 'react-i18next';
import { useMyCustody } from '@/api/custody';
import type { CustodyRow } from '@/api/custody';
import { DataTable } from '@/components/DataTable';
import { PageHead } from '@/components/PageHead';
import { useListState } from '@/components/useListState';
import { custodyColumns } from './columns';

/** What the signed-in person holds and has to give back. */
export default function MyCustodyPage() {
  const { t, i18n } = useTranslation('workflow');
  const list = useListState<Record<string, never>>({});
  const rows = useMyCustody(list.params);
  return (
    <>
      <PageHead title={t('custody.mine')} note={t('custody.mineNote')} />
      <div className="card">
        <DataTable<CustodyRow>
          caption={t('custody.mine')}
          rowKey={(r) => r.id}
          columns={custodyColumns(t, i18n.language)}
          rows={rows.data?.results}
          total={rows.data?.count ?? 0}
          state={list.table}
          onChange={list.setTable}
          loading={rows.isFetching}
          error={rows.error}
          onRetry={() => void rows.refetch()}
          emptyTitle={t('custody.mineEmpty')}
        />
      </div>
    </>
  );
}
export { MyCustodyPage as Component };
