import { useTranslation } from 'react-i18next';
import type { AppNotification } from '@/api/notifications';
import { formatDateTime } from '@/components/datetime';

/** Notifications as a list of buttons; unread ones are bold and say so to a screen reader. */
export function NotificationItems({
  items,
  onOpen,
}: {
  items: AppNotification[];
  onOpen: (n: AppNotification) => void;
}) {
  const { t, i18n } = useTranslation('notifications');
  return (
    <ul className="notification-list">
      {items.map((n) => (
        <li key={n.id}>
          <button
            type="button"
            className={n.read_at ? 'notification' : 'notification unread'}
            onClick={() => onOpen(n)}
          >
            <span className="notification-title">
              {!n.read_at && <span className="sr-only">{t('list.unread')}: </span>}
              {n.title}
            </span>
            <span className="notification-body">{n.body}</span>
            <span className="muted">{formatDateTime(n.created_at, i18n.language)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
