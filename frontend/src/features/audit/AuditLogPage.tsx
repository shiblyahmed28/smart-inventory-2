import { Button, Input, Select } from 'antd';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { AuditEntry } from '@/api/audit';
import { useCursorList } from '@/api/cursor';
import { ChangesDiff } from '@/components/ChangesDiff';
import { CursorTable } from '@/components/CursorTable';
import { formatDateTime } from '@/components/datetime';
import { PageHead } from '@/components/PageHead';

const OBJECT_TYPES = [
  'organizations.organization',
  'organizations.orgunit',
  'organizations.costcentre',
  'organizations.fiscalyear',
  'organizations.organizationmembership',
  'accounts.user',
  'accounts.employee',
  'rbac.role',
  'rbac.roleassignment',
  'audit.apisession',
  'files.attachment',
  'settings_registry.settingvalue',
  'settings_registry.featureflag',
  'settings_registry.terminologyoverride',
  'settings_registry.numberseries',
  'notifications.notificationrule',
  'notifications.notificationtemplate',
  'notifications.emailconfiguration',
];

/** The organization's audit log, newest first, with what changed in each entry. */
export default function AuditLogPage() {
  const { t, i18n } = useTranslation('audit');
  const [objectType, setObjectType] = useState<string>();
  const [action, setAction] = useState('');
  const [typed, setTyped] = useState('');
  const list = useCursorList<AuditEntry>('audit-logs', '/api/v1/audit-logs/', {
    object_type: objectType,
    action,
  });
  const typeName = (type: string) =>
    t(`log.type.${type.replace('.', '_')}`, { defaultValue: type });

  return (
    <>
      <PageHead title={t('log.title')} note={t('log.note')} />
      <div className="card">
        <div className="filter-bar" role="search">
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder={t('log.record')}
            aria-label={t('log.record')}
            value={objectType}
            onChange={setObjectType}
            style={{ minWidth: 220 }}
            options={OBJECT_TYPES.map((value) => ({ value, label: typeName(value) }))}
          />
          <Input.Search
            allowClear
            placeholder={t('log.actionFilter')}
            aria-label={t('log.actionFilter')}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            onSearch={(value) => setAction(value.trim())}
            style={{ maxWidth: 320 }}
          />
          <Button
            onClick={() => {
              setObjectType(undefined);
              setAction('');
              setTyped('');
            }}
          >
            {t('table.resetFilters', { ns: 'common' })}
          </Button>
        </div>
        <CursorTable<AuditEntry>
          caption={t('log.title')}
          list={list}
          emptyTitle={t('log.emptyTitle')}
          emptyText={t('log.emptyText')}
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
              title: t('log.record'),
              key: 'object',
              render: (_, e) => (
                <div>
                  <div className="break">{e.object_repr}</div>
                  <div className="muted">{typeName(e.object_type)}</div>
                </div>
              ),
            },
            {
              title: t('log.changes'),
              key: 'changes',
              render: (_, e) => <ChangesDiff changes={e.changes} />,
            },
            {
              title: t('log.by'),
              key: 'by',
              render: (_, e) => (e.actor_type === 'SYSTEM' ? t('log.system') : (e.ip ?? '—')),
            },
          ]}
        />
      </div>
    </>
  );
}
export { AuditLogPage as Component };
