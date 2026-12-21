import {
  Alert,
  Button,
  Radio,
  Segmented,
  Select,
  Space,
  Statistic,
  Steps,
  Upload,
  message,
} from 'antd';
import type { TableColumnsType, UploadFile } from 'antd';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { ApiError } from '@/api/client';
import { errorText } from '@/api/errors';
import {
  IMPORT_MODES,
  downloadFile,
  errorFilePath,
  exportPath,
  isBusy,
  templatePath,
  useImportAction,
  useImportEntities,
  useImportJob,
  useImportJobs,
  useImportRows,
  useUploadImport,
} from '@/api/imports';
import type { ImportEntityInfo, ImportJob, ImportMode, ImportRow, RowOutcome } from '@/api/imports';
import { DataTable } from '@/components/DataTable';
import { formatDateTime } from '@/components/datetime';
import { PageHead } from '@/components/PageHead';
import { StatusTag } from '@/components/StatusTag';
import type { Status } from '@/components/StatusTag';
import { useListState } from '@/components/useListState';
import { ErrorState, LoadingState } from '@/components/states';

const OUTCOME_STATUS: Record<string, Status> = {
  CREATE: 'active',
  UPDATE: 'info',
  UNCHANGED: 'inactive',
  ERROR: 'danger',
  PENDING: 'inactive',
};
const JOB_STATUS: Record<string, Status> = {
  UPLOADED: 'info',
  VALIDATING: 'info',
  VALIDATED: 'warning',
  COMMITTING: 'info',
  COMPLETED: 'active',
  FAILED: 'danger',
  DISCARDED: 'inactive',
};

const stepOf = (job: ImportJob | undefined): number => {
  if (!job) return 0;
  if (job.status === 'COMPLETED' || job.status === 'COMMITTING') return 2;
  if (job.status === 'FAILED' || job.status === 'DISCARDED') return 2;
  return 1;
};

/** Import / export master data with Excel: upload → check (a dry run that writes nothing) → import. */
export function ImportsPage() {
  const { t, i18n } = useTranslation('imports');
  const bn = i18n.language === 'bn';
  const entities = useImportEntities();
  const upload = useUploadImport();
  const commit = useImportAction('commit');
  const discard = useImportAction('discard');
  const [query] = useSearchParams(); // another screen may link to one kind of data
  const [entityKey, setEntityKey] = useState<string | undefined>(query.get('entity') ?? undefined);
  const [mode, setMode] = useState<ImportMode>('ALL_OR_NOTHING');
  const [files, setFiles] = useState<UploadFile[]>([]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<RowOutcome | undefined>();
  const [page, setPage] = useState(1);
  const [uploadError, setUploadError] = useState<string>();
  const job = useImportJob(jobId);
  const rows = useImportRows(jobId, outcome, page, job.data?.status);
  const history = useListState({});

  const entityList = entities.data ?? [];
  const entity = entityList.find((e) => e.key === (job.data?.entity ?? entityKey));
  const labelOf = (e: ImportEntityInfo | undefined) => (e ? (bn ? e.label_bn : e.label_en) : '');
  const jobs = useImportJobs(history.params);

  const fail = (error: unknown) => void message.error(errorText(error));
  const download = (path: string, name: string) => void downloadFile(path, name).catch(fail);

  const startOver = () => {
    setJobId(null);
    setFiles([]);
    setOutcome(undefined);
    setPage(1);
    setUploadError(undefined);
  };

  const send = () => {
    const file = files[0]?.originFileObj;
    if (!entityKey || !file) return;
    setUploadError(undefined);
    upload.mutate(
      { entity: entityKey, mode, file },
      {
        onSuccess: (created) => {
          setJobId(created.id);
          setOutcome(undefined);
          setPage(1);
        },
        onError: (error) =>
          setUploadError(
            error instanceof ApiError ? error.localized(i18n.language) : errorText(error),
          ),
      },
    );
  };

  const columnTitles = useMemo(() => {
    const byKey = new Map((entity?.columns ?? []).map((c) => [c.key, bn ? c.bn : c.en]));
    return (key: string) => byKey.get(key) ?? key;
  }, [entity, bn]);

  const rowColumns: TableColumnsType<ImportRow> = useMemo(() => {
    const dataKeys = (job.data?.columns ?? []).slice(0, 6);
    return [
      { title: t('row'), dataIndex: 'row_number', key: 'row_number', width: 70 },
      {
        title: t('outcome.title'),
        dataIndex: 'outcome',
        key: 'outcome',
        render: (value: string) => (
          <StatusTag status={OUTCOME_STATUS[value] ?? 'inactive'} label={t(`outcome.${value}`)} />
        ),
      },
      ...dataKeys.map((key) => ({
        title: columnTitles(key),
        key,
        render: (_: unknown, row: ImportRow) => row.data[key] ?? '',
      })),
      {
        title: t('problems'),
        key: 'errors',
        render: (_: unknown, row: ImportRow) =>
          row.errors.length === 0 ? (
            ''
          ) : (
            <ul className="plain-list">
              {row.errors.map((e, index) => (
                <li key={index}>
                  <b>{columnTitles(e.column)}</b>:{' '}
                  {bn ? e.message_bn || e.message_en : e.message_en}
                </li>
              ))}
            </ul>
          ),
      },
    ];
  }, [job.data?.columns, columnTitles, bn, t]);

  const current = job.data;
  const blockedByErrors = current?.mode === 'ALL_OR_NOTHING' && (current?.error_count ?? 0) > 0;
  const nothingToDo = current !== undefined && current.created_count + current.updated_count === 0;

  const historyColumns: TableColumnsType<ImportJob> = [
    {
      title: t('history.when'),
      dataIndex: 'created_at',
      key: 'created_at',
      render: (value: string) => formatDateTime(value, i18n.language),
    },
    {
      title: t('history.kind'),
      dataIndex: 'entity',
      key: 'entity',
      render: (value: string) => labelOf(entityList.find((e) => e.key === value)) || value,
    },
    { title: t('history.file'), dataIndex: 'file_name', key: 'file_name' },
    {
      title: t('history.status'),
      dataIndex: 'status',
      key: 'status',
      render: (value: string) => (
        <StatusTag status={JOB_STATUS[value] ?? 'inactive'} label={t(`status.${value}`)} />
      ),
    },
    {
      title: t('history.result'),
      key: 'result',
      render: (_, j) =>
        t('history.counts', { c: j.created_count, u: j.updated_count, e: j.error_count }),
    },
    { title: t('history.by'), dataIndex: 'created_by_name', key: 'created_by_name' },
    {
      title: '',
      key: 'open',
      render: (_, j) => (
        <Button size="small" onClick={() => setJobId(j.id)}>
          {t('history.open')}
        </Button>
      ),
    },
  ];

  return (
    <>
      <PageHead title={t('title')} note={t('note')} />
      <div className="card stack">
        <div className="card-head">
          <h2>{t('wizard.title')}</h2>
        </div>
        <Steps
          size="small"
          current={stepOf(current)}
          items={[
            { title: t('steps.upload') },
            { title: t('steps.preview') },
            { title: t('steps.commit') },
          ]}
        />
        {entities.isLoading && <LoadingState />}
        {entities.isError && (
          <ErrorState title={t('loadError')} onRetry={() => void entities.refetch()} />
        )}
        {entities.data && entityList.length === 0 && (
          <Alert type="info" showIcon title={t('noEntities')} />
        )}

        {entities.data && !jobId && (
          <div className="stack">
            <div className="import-options">
              <div>
                <label htmlFor="import-entity">{t('wizard.kind')}</label>
                <Select
                  id="import-entity"
                  style={{ width: '100%' }}
                  value={entityKey}
                  placeholder={t('wizard.kindPlaceholder')}
                  options={entityList.map((e) => ({ value: e.key, label: labelOf(e) }))}
                  onChange={setEntityKey}
                />
              </div>
              <div>
                <div id="import-mode-label">{t('wizard.mode')}</div>
                <Radio.Group
                  aria-labelledby="import-mode-label"
                  value={mode}
                  onChange={(e) => setMode(e.target.value as ImportMode)}
                >
                  {IMPORT_MODES.map((m) => (
                    <Radio key={m} value={m}>
                      {t(`mode.${m}`)}
                    </Radio>
                  ))}
                </Radio.Group>
                <div className="muted">{t(`modeHint.${mode}`)}</div>
              </div>
            </div>
            <Space wrap>
              <Button
                disabled={!entityKey}
                onClick={() =>
                  entityKey &&
                  download(templatePath(entityKey), `${entityKey.toLowerCase()}-template.xlsx`)
                }
              >
                {t('wizard.template')}
              </Button>
              {entity?.can_export !== false && (
                <Button
                  disabled={!entityKey}
                  onClick={() =>
                    entityKey &&
                    download(exportPath(entityKey), `${entityKey.toLowerCase()}-export.xlsx`)
                  }
                >
                  {t('wizard.export')}
                </Button>
              )}
            </Space>
            <Upload.Dragger
              accept=".xlsx,.csv"
              maxCount={1}
              fileList={files}
              beforeUpload={() => false}
              onChange={(info) => setFiles(info.fileList.slice(-1))}
            >
              <p>{t('wizard.drop')}</p>
              <p className="muted">{t('wizard.limits')}</p>
            </Upload.Dragger>
            {uploadError && <Alert type="error" showIcon title={uploadError} />}
            <div>
              <Button
                type="primary"
                loading={upload.isPending}
                disabled={!entityKey || files.length === 0}
                onClick={send}
              >
                {t('wizard.check')}
              </Button>
            </div>
          </div>
        )}

        {jobId && job.isLoading && <LoadingState />}
        {jobId && job.isError && (
          <ErrorState title={t('loadError')} onRetry={() => void job.refetch()} />
        )}
        {current && (
          <div className="stack">
            <div>
              <b>{labelOf(entity) || current.entity}</b> · {current.file_name}{' '}
              <StatusTag
                status={JOB_STATUS[current.status] ?? 'inactive'}
                label={t(`status.${current.status}`)}
              />
            </div>
            {current.warnings.map((w) => (
              <Alert
                key={w.code}
                type="warning"
                showIcon
                title={bn ? w.message_bn : w.message_en}
              />
            ))}
            {isBusy(current.status) && (
              <div role="status" aria-live="polite">
                <LoadingState />
                <div className="muted">
                  {current.status === 'COMMITTING' ? t('busy.committing') : t('busy.validating')}
                </div>
              </div>
            )}
            {current.status === 'FAILED' && (
              <Alert type="error" showIcon title={t('failed')} description={current.failure} />
            )}
            {current.status === 'DISCARDED' && (
              <Alert type="info" showIcon title={t('discarded')} />
            )}
            {!isBusy(current.status) && current.status !== 'DISCARDED' && (
              <>
                <Space size="large" wrap>
                  <Statistic title={t('count.rows')} value={current.row_count} />
                  <Statistic title={t('count.create')} value={current.created_count} />
                  <Statistic title={t('count.update')} value={current.updated_count} />
                  <Statistic title={t('count.unchanged')} value={current.unchanged_count} />
                  <Statistic title={t('count.error')} value={current.error_count} />
                </Space>
                {current.status === 'VALIDATED' && (
                  <Alert
                    type={blockedByErrors ? 'error' : 'info'}
                    showIcon
                    title={blockedByErrors ? t('blocked') : t('checked')}
                  />
                )}
                {current.status === 'COMPLETED' && (
                  <Alert type="success" showIcon title={t('done')} />
                )}
                <Segmented
                  aria-label={t('filter.label')}
                  value={outcome ?? 'ALL'}
                  options={[
                    { value: 'ALL', label: t('filter.all') },
                    { value: 'ERROR', label: t('filter.errors') },
                    { value: 'CREATE', label: t('outcome.CREATE') },
                    { value: 'UPDATE', label: t('outcome.UPDATE') },
                  ]}
                  onChange={(value) => {
                    setOutcome(value === 'ALL' ? undefined : (value as RowOutcome));
                    setPage(1);
                  }}
                />
                <DataTable<ImportRow>
                  rowKey={(r) => r.id}
                  columns={rowColumns}
                  rows={rows.data?.results}
                  total={rows.data?.count ?? 0}
                  state={{ page, pageSize: 20, ordering: '' }}
                  onChange={(next) => setPage(next.page)}
                  loading={rows.isFetching}
                  error={rows.error}
                  onRetry={() => void rows.refetch()}
                  emptyTitle={t('rows.empty')}
                  caption={t('rows.caption')}
                />
              </>
            )}
            <Space wrap>
              {current.status === 'VALIDATED' && (
                <Button
                  type="primary"
                  disabled={blockedByErrors || nothingToDo}
                  loading={commit.isPending}
                  onClick={() => commit.mutate(current.id, { onError: fail })}
                >
                  {t('commit')}
                </Button>
              )}
              {current.error_count > 0 && !isBusy(current.status) && (
                <Button
                  onClick={() =>
                    download(
                      errorFilePath(current.id),
                      `import-errors-${current.entity.toLowerCase()}.xlsx`,
                    )
                  }
                >
                  {t('errorFile')}
                </Button>
              )}
              {current.status === 'VALIDATED' && (
                <Button
                  loading={discard.isPending}
                  onClick={() =>
                    discard.mutate(current.id, { onSuccess: startOver, onError: fail })
                  }
                >
                  {t('discard')}
                </Button>
              )}
              {!isBusy(current.status) && <Button onClick={startOver}>{t('another')}</Button>}
            </Space>
          </div>
        )}
      </div>

      <div className="card stack">
        <div className="card-head">
          <h2>{t('history.title')}</h2>
        </div>
        <DataTable<ImportJob>
          rowKey={(j) => j.id}
          columns={historyColumns}
          rows={jobs.data?.results}
          total={jobs.data?.count ?? 0}
          state={history.table}
          onChange={history.setTable}
          loading={jobs.isFetching}
          error={jobs.error}
          onRetry={() => void jobs.refetch()}
          emptyTitle={t('history.empty')}
          emptyText={t('history.emptyText')}
          caption={t('history.title')}
        />
      </div>
    </>
  );
}
export { ImportsPage as Component };
