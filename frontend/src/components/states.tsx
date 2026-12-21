import { Alert, Button, Empty, Skeleton } from 'antd';
import { useTranslation } from 'react-i18next';

/** Shared loading, empty and error states: every page has all three (AGENTS.md). */
export function LoadingState() {
  const { t } = useTranslation();
  return (
    <div role="status" aria-live="polite" aria-label={t('loading')}>
      <Skeleton active paragraph={{ rows: 3 }} />
    </div>
  );
}

export function EmptyState({ title, text }: { title: string; text?: string }) {
  return (
    <Empty
      image={Empty.PRESENTED_IMAGE_SIMPLE}
      description={
        <div>
          <b>{title}</b>
          {text && <div className="muted">{text}</div>}
        </div>
      }
    />
  );
}

export function ErrorState({
  title,
  text,
  onRetry,
}: {
  title: string;
  text?: string;
  onRetry?: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Alert
      type="error"
      showIcon
      title={title}
      description={text}
      action={onRetry ? <Button onClick={onRetry}>{t('retry')}</Button> : undefined}
    />
  );
}
