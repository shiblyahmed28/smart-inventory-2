import { Button } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { ApiSession } from '@/api/audit';
import { useSessionActions } from '@/api/audit';
import { useCursorList } from '@/api/cursor';
import { ConfirmDangerous } from '@/components/ConfirmDangerous';
import { CursorTable } from '@/components/CursorTable';
import { formatDateTime } from '@/components/datetime';

type Props =
  | { mode: 'mine' }
  | {
      mode: 'admin';
      /** Only this person's sessions. */
      userId?: string;
    };

/** Open sessions, each with the action that ends it: "End" for your own, "Force logout" for somebody else's. */
export function SessionsTable(props: Props) {
  const { t, i18n } = useTranslation('audit');
  const mine = props.mode === 'mine';
  const list = useCursorList<ApiSession>(
    'sessions',
    mine ? '/api/v1/me/sessions/' : '/api/v1/sessions/',
    mine ? {} : { user: props.userId },
  );
  const actions = useSessionActions();
  const [target, setTarget] = useState<ApiSession | null>(null);
  const action = mine ? actions.endMine : actions.forceLogout;
  const label = mine ? t('sessions.end') : t('sessions.forceLogout');

  return (
    <>
      <CursorTable<ApiSession>
        caption={t('sessions.caption')}
        list={list}
        emptyTitle={t('sessions.emptyTitle')}
        emptyText={t('sessions.emptyText')}
        columns={[
          ...(mine
            ? []
            : [
                {
                  title: t('sessions.user'),
                  key: 'username',
                  render: (_: unknown, s: ApiSession) => <span className="mono">{s.username}</span>,
                },
              ]),
          {
            title: t('sessions.lastSeen'),
            key: 'last_seen_at',
            render: (_, s) => formatDateTime(s.last_seen_at, i18n.language),
          },
          {
            title: t('sessions.started'),
            key: 'started_at',
            render: (_, s) => formatDateTime(s.started_at, i18n.language),
          },
          { title: t('sessions.ip'), key: 'ip', render: (_, s) => s.ip ?? '—' },
          {
            title: t('sessions.device'),
            key: 'user_agent',
            render: (_, s) => (
              <span className="clip" title={s.user_agent}>
                {s.user_agent || '—'}
              </span>
            ),
          },
          {
            title: '',
            key: 'action',
            render: (_, s) => (
              <Button size="small" danger onClick={() => setTarget(s)}>
                {label}
              </Button>
            ),
          },
        ]}
      />
      <ConfirmDangerous
        open={target !== null}
        title={mine ? t('sessions.endTitle') : t('sessions.forceTitle')}
        text={mine ? t('sessions.endText') : t('sessions.forceText')}
        confirmWord={target?.username ?? ''}
        okText={label}
        loading={action.isPending}
        onCancel={() => setTarget(null)}
        onConfirm={() => target && action.mutate(target.id, { onSettled: () => setTarget(null) })}
      />
    </>
  );
}
