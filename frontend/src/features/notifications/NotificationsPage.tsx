import { Button, Pagination } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { useReadActions } from '@/api/notifications';
import type { AppNotification } from '@/api/notifications';
import { usePagedList } from '@/api/paged';
import { PageHead } from '@/components/PageHead';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { NotificationItems } from './NotificationItems';

/** All my notifications in this organization. */
export default function NotificationsPage() {
  const { t } = useTranslation('notifications');
  const navigate = useNavigate();
  const [page, setPage] = useState(1);
  const list = usePagedList<AppNotification>('notifications', '/api/v1/notifications/', { page });
  const actions = useReadActions();

  const openOne = (n: AppNotification) => {
    if (!n.read_at) actions.read.mutate(n.id);
    if (n.link.startsWith('/') && !n.link.startsWith('//')) void navigate(n.link);
  };

  let body;
  if (list.isLoading) body = <LoadingState />;
  else if (list.isError || !list.data)
    body = <ErrorState title={t('list.errorTitle')} onRetry={() => void list.refetch()} />;
  else if (list.data.results.length === 0)
    body = <EmptyState title={t('list.emptyTitle')} text={t('list.emptyText')} />;
  else
    body = (
      <>
        <NotificationItems items={list.data.results} onOpen={openOne} />
        <Pagination
          current={page}
          pageSize={25}
          total={list.data.count}
          onChange={setPage}
          hideOnSinglePage
          showSizeChanger={false}
        />
      </>
    );

  return (
    <>
      <PageHead
        title={t('list.title')}
        note={t('list.note')}
        actions={
          <Button loading={actions.readAll.isPending} onClick={() => actions.readAll.mutate()}>
            {t('list.markAllRead')}
          </Button>
        }
      />
      <div className="card">{body}</div>
    </>
  );
}
export { NotificationsPage as Component };
