import { Select } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { LoginEvent } from '@/api/audit';
import { useCursorList } from '@/api/cursor';
import { CursorTable } from '@/components/CursorTable';
import { formatDateTime } from '@/components/datetime';

const EVENT_TYPES = ['LOGIN', 'LOGIN_ERROR', 'LOGOUT'];

type Props = { mode: 'mine' } | { mode: 'admin'; userId?: string };

/** Sign-ins, failed attempts and sign-outs, newest first. */
export function LoginsTable(props: Props) {
  const { t, i18n } = useTranslation('audit');
  const mine = props.mode === 'mine';
  const [eventType, setEventType] = useState<string>();
  const list = useCursorList<LoginEvent>(
    'login-events',
    mine ? '/api/v1/me/login-events/' : '/api/v1/login-events/',
    { event_type: eventType, user: mine ? undefined : props.userId },
  );
  const eventName = (type: string) => t(`logins.event.${type}`, { defaultValue: type });
  return (
    <>
      <div className="filter-bar">
        <Select
          allowClear
          placeholder={t('logins.what')}
          aria-label={t('logins.what')}
          value={eventType}
          onChange={setEventType}
          style={{ minWidth: 200 }}
          options={EVENT_TYPES.map((value) => ({ value, label: eventName(value) }))}
        />
      </div>
      <CursorTable<LoginEvent>
        caption={t('logins.caption')}
        list={list}
        emptyTitle={t('logins.emptyTitle')}
        emptyText={t('logins.emptyText')}
        columns={[
          {
            title: t('log.when'),
            key: 'at',
            render: (_, e) => formatDateTime(e.at, i18n.language),
          },
          ...(mine
            ? []
            : [
                {
                  title: t('sessions.user'),
                  key: 'user',
                  render: (_: unknown, e: LoginEvent) => (
                    <span className="mono">{e.username_attempted || '—'}</span>
                  ),
                },
              ]),
          { title: t('logins.what'), key: 'event', render: (_, e) => eventName(e.event_type) },
          { title: t('sessions.ip'), key: 'ip', render: (_, e) => e.ip ?? '—' },
          {
            title: t('sessions.device'),
            key: 'device',
            render: (_, e) => [e.browser, e.os, e.device].filter(Boolean).join(' · ') || '—',
          },
          {
            title: t('logins.place'),
            key: 'place',
            render: (_, e) => [e.geo_city, e.geo_country].filter(Boolean).join(', ') || '—',
          },
        ]}
      />
    </>
  );
}
