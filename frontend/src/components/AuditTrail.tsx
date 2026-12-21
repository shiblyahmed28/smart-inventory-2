import { useTranslation } from 'react-i18next';
import type { AuditEntry } from '@/api/audit';
import { useCursorList } from '@/api/cursor';
import { useCan } from '@/auth/useCan';
import { ChangesDiff } from './ChangesDiff';
import { CursorTable } from './CursorTable';
import { formatDateTime } from './datetime';

/** The audit history of one record, for its detail page. Shows nothing without `audit.log.view`. */
export function AuditTrail({ objectType, objectId }: { objectType: string; objectId: string }) {
  const can = useCan();
  return can('audit.log.view') ? <Trail objectType={objectType} objectId={objectId} /> : null;
}

function Trail({ objectType, objectId }: { objectType: string; objectId: string }) {
  const { t, i18n } = useTranslation('audit');
  const list = useCursorList<AuditEntry>('audit-logs', '/api/v1/audit-logs/', {
    object_type: objectType,
    object_id: objectId,
  });
  return (
    <section aria-label={t('trail.title')}>
      <div className="card-head">
        <h2>{t('trail.title')}</h2>
      </div>
      <CursorTable<AuditEntry>
        caption={t('trail.title')}
        list={list}
        emptyTitle={t('trail.empty')}
        columns={[
          {
            title: t('log.when'),
            key: 'at',
            render: (_, e) => formatDateTime(e.at, i18n.language),
          },
          {
            title: t('log.action'),
            key: 'action',
            render: (_, e) => <span className="mono">{e.action}</span>,
          },
          {
            title: t('log.changes'),
            key: 'changes',
            render: (_, e) => <ChangesDiff changes={e.changes} />,
          },
        ]}
      />
    </section>
  );
}
