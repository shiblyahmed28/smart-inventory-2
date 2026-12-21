import { Button, Table } from 'antd';
import type { TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import { EmptyState, ErrorState } from './states';

interface Props<T> {
  caption: string;
  columns: TableColumnsType<T>;
  list: {
    rows: T[] | undefined;
    isLoading: boolean;
    isError: boolean;
    hasNextPage: boolean;
    isFetchingNextPage: boolean;
    fetchNextPage: () => unknown;
    refetch: () => unknown;
  };
  emptyTitle: string;
  emptyText?: string;
}

/** A table over a cursor-paginated list, with "load more" and the loading, empty and error states. */
export function CursorTable<T extends { id: string }>({
  caption,
  columns,
  list,
  emptyTitle,
  emptyText,
}: Props<T>) {
  const { t } = useTranslation();
  if (list.isError && !list.rows) {
    return (
      <ErrorState
        title={t('table.errorTitle')}
        text={t('table.errorText')}
        onRetry={() => void list.refetch()}
      />
    );
  }
  return (
    <>
      <Table<T>
        aria-label={caption}
        size="small"
        rowKey="id"
        columns={columns}
        dataSource={list.rows ?? []}
        loading={list.isLoading}
        pagination={false}
        scroll={{ x: 'max-content' }}
        locale={{
          emptyText: list.isLoading ? ' ' : <EmptyState title={emptyTitle} text={emptyText} />,
        }}
      />
      {list.hasNextPage && (
        <div className="load-more">
          <Button loading={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>
            {t('table.loadMore')}
          </Button>
        </div>
      )}
    </>
  );
}
