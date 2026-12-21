import { Alert, Button, List } from 'antd';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { errorText } from '@/api/errors';
import { ApiError } from '@/api/errors';
import { attachmentDownloadUrl, useAttachments, useUploadAttachment } from '@/api/files';
import { useCan } from '@/auth/useCan';
import { localizeDigits } from '@/i18n/digits';
import { formatDateTime } from './datetime';
import { EmptyState, ErrorState, LoadingState } from './states';

function sizeText(bytes: number, language: string): string {
  const [value, unit] =
    bytes >= 1024 * 1024
      ? [(bytes / 1024 / 1024).toFixed(1), 'MB']
      : [Math.ceil(bytes / 1024), 'KB'];
  return `${localizeDigits(value, language)} ${unit}`;
}

function reasonOf(error: unknown): string {
  if (error instanceof ApiError && error.details.length > 0) return error.details[0]!.message;
  return errorText(error);
}

/** Files attached to one record (owner types: docs/modules/audit.md). Shows nothing without the view permission. */
export function AttachmentList({ ownerType, ownerId }: { ownerType: string; ownerId: string }) {
  const { t, i18n } = useTranslation('audit');
  const can = useCan();
  const mayView = can('files.attachment.view');
  const files = useAttachments(ownerType, ownerId, mayView);
  const upload = useUploadAttachment(ownerType, ownerId);
  const input = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState<string | null>(null);

  if (!mayView) return null;

  const download = async (id: string) => {
    setProblem(null);
    try {
      const { url } = await attachmentDownloadUrl(id);
      const link = document.createElement('a');
      link.href = url;
      link.rel = 'noopener';
      link.download = '';
      link.click();
    } catch (error) {
      setProblem(reasonOf(error));
    }
  };

  let body;
  if (files.isLoading) body = <LoadingState />;
  else if (files.isError)
    body = <ErrorState title={t('attachments.errorTitle')} onRetry={() => void files.refetch()} />;
  else if (!files.data?.results.length) body = <EmptyState title={t('attachments.empty')} />;
  else
    body = (
      <List
        size="small"
        dataSource={files.data.results}
        renderItem={(file) => (
          <List.Item
            actions={[
              <Button key="get" size="small" onClick={() => void download(file.id)}>
                {t('attachments.download')}
              </Button>,
            ]}
          >
            <List.Item.Meta
              title={<span className="break">{file.original_name}</span>}
              description={`${sizeText(file.size, i18n.language)} · ${formatDateTime(file.created_at, i18n.language)}`}
            />
          </List.Item>
        )}
      />
    );

  return (
    <section aria-label={t('attachments.title')}>
      <div className="card-head">
        <h2>{t('attachments.title')}</h2>
        {can('files.attachment.upload') && (
          <>
            <input
              ref={input}
              type="file"
              hidden
              data-testid="attachment-input"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = '';
                if (!file) return;
                setProblem(null);
                upload.mutate(file, { onError: (error) => setProblem(reasonOf(error)) });
              }}
            />
            <Button size="small" loading={upload.isPending} onClick={() => input.current?.click()}>
              {t('attachments.upload')}
            </Button>
          </>
        )}
      </div>
      {problem && (
        <Alert
          type="error"
          showIcon
          closable
          title={problem}
          onClose={() => setProblem(null)}
          style={{ marginBottom: 8 }}
        />
      )}
      {body}
    </section>
  );
}
