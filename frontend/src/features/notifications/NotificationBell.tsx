import { Button, Drawer } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';
import { useReadActions, useRecentNotifications, useUnreadCount } from '@/api/notifications';
import type { AppNotification } from '@/api/notifications';
import { EmptyState, ErrorState, LoadingState } from '@/components/states';
import { localizeDigits } from '@/i18n/digits';
import { Icon } from '@/layouts/icons';
import { NotificationItems } from './NotificationItems';

/** The header bell: unread count, and a drawer with the newest notifications. */
export function NotificationBell() {
  const { t, i18n } = useTranslation('notifications');
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const unread = useUnreadCount();
  const recent = useRecentNotifications(open);
  const actions = useReadActions();
  const count = unread.data?.count ?? 0;

  const openOne = (n: AppNotification) => {
    if (!n.read_at) actions.read.mutate(n.id);
    setOpen(false);
    // only paths inside this app
    if (n.link.startsWith('/') && !n.link.startsWith('//')) void navigate(n.link);
  };

  let body;
  if (recent.isLoading) body = <LoadingState />;
  else if (recent.isError || !recent.data)
    body = <ErrorState title={t('list.errorTitle')} onRetry={() => void recent.refetch()} />;
  else if (recent.data.results.length === 0)
    body = <EmptyState title={t('list.emptyTitle')} text={t('list.emptyText')} />;
  else body = <NotificationItems items={recent.data.results} onOpen={openOne} />;

  return (
    <>
      <button
        type="button"
        className="icon-btn"
        aria-label={t('shell.notifications', { ns: 'common' })}
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        <Icon name="bell" />
        {count > 0 && (
          <span className="dot" data-testid="unread-count">
            {localizeDigits(count > 99 ? '99+' : count, i18n.language)}
          </span>
        )}
      </button>
      <Drawer
        open={open}
        onClose={() => setOpen(false)}
        title={t('list.title')}
        extra={
          count > 0 && (
            <Button
              size="small"
              loading={actions.readAll.isPending}
              onClick={() => actions.readAll.mutate()}
            >
              {t('list.markAllRead')}
            </Button>
          )
        }
        styles={{ wrapper: { maxWidth: '100vw' } }}
      >
        {body}
        <p className="drawer-footer">
          <Link to="/notifications" onClick={() => setOpen(false)}>
            {t('list.viewAll')}
          </Link>
        </p>
      </Drawer>
    </>
  );
}
