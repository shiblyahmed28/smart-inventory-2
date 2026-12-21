import { useTranslation } from 'react-i18next';

const show = (value: unknown): string =>
  value === null || value === undefined || value === ''
    ? '—'
    : typeof value === 'object'
      ? JSON.stringify(value)
      : String(value);

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

/** The `changes` of an audit entry: each field with its old and new value, or the plain facts recorded. */
export function ChangesDiff({ changes }: { changes: Record<string, unknown> | null }) {
  const { t } = useTranslation('audit');
  if (!changes || Object.keys(changes).length === 0) return <span className="muted">—</span>;
  const { before, after, ...rest } = changes;
  const rows: { field: string; before?: unknown; after: unknown }[] = [];
  if (isRecord(before) || isRecord(after)) {
    const old = isRecord(before) ? before : {};
    const now = isRecord(after) ? after : {};
    for (const field of new Set([...Object.keys(old), ...Object.keys(now)]))
      rows.push({ field, before: old[field], after: now[field] });
    for (const [field, value] of Object.entries(rest)) rows.push({ field, after: value });
  } else if ('before' in changes || 'after' in changes) {
    rows.push({ field: show(rest.key ?? ''), before, after });
  } else {
    for (const [field, value] of Object.entries(changes)) rows.push({ field, after: value });
  }
  return (
    <ul className="diff">
      {rows.map((row) => (
        <li key={row.field}>
          <span className="mono">{row.field}</span>:{' '}
          {row.before !== undefined && row.before !== null && (
            <>
              <del aria-label={t('log.before')}>{show(row.before)}</del>
              {' → '}
            </>
          )}
          <ins aria-label={t('log.after')}>{show(row.after)}</ins>
        </li>
      ))}
    </ul>
  );
}
