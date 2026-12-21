import { localizeDigits } from '@/i18n/digits';
import { Button, Checkbox, Dropdown, Table } from 'antd';
import type { TableColumnsType, TablePaginationConfig } from 'antd';
import type { SorterResult } from 'antd/es/table/interface';
import { useMemo, useState } from 'react';
import type { Key, ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { EmptyState, ErrorState } from './states';

export interface TableState {
  page: number;
  pageSize: number;
  /** DRF ordering, e.g. `-name_en`; empty = server default. */
  ordering: string;
}

interface Props<T> {
  rowKey: (row: T) => string;
  columns: TableColumnsType<T>;
  rows: T[] | undefined;
  total: number;
  state: TableState;
  onChange: (next: TableState) => void;
  loading: boolean;
  error?: unknown;
  onRetry?: () => void;
  /** Shown when there are no rows. */
  emptyTitle: string;
  emptyText?: string;
  caption: string;
  /** Columns that start hidden (column chooser). */
  hiddenByDefault?: string[];
  onRowClick?: (row: T) => void;
  /** A footer row: a total under each column that has one, the label under the columns before the first. */
  totals?: { label: ReactNode; cells: Record<string, ReactNode> };
  /** Tick boxes for a bulk action; the ticks stay while paging. */
  selection?: { keys: Key[]; onChange: (keys: Key[]) => void };
}

/** Server-side paging and sorting, a column chooser, and the three states every list page needs. */
export function DataTable<T extends object>({
  rowKey,
  columns,
  rows,
  total,
  state,
  onChange,
  loading,
  error,
  onRetry,
  emptyTitle,
  emptyText,
  caption,
  hiddenByDefault = [],
  onRowClick,
  totals,
  selection,
}: Props<T>) {
  const { t, i18n } = useTranslation();
  const digits = (value: string | number) => localizeDigits(value, i18n.language);
  const [hidden, setHidden] = useState<string[]>(hiddenByDefault);
  const keyOf = (c: { key?: Key; dataIndex?: unknown }) => String(c.key ?? c.dataIndex ?? '');
  const visible = useMemo(
    () => columns.filter((c) => !hidden.includes(keyOf(c))),
    [columns, hidden],
  );
  const sortField = state.ordering.replace(/^-/, '');
  const shown = useMemo(
    () =>
      visible.map((c) =>
        'sorter' in c && c.sorter
          ? {
              ...c,
              sortOrder:
                sortField === keyOf(c)
                  ? state.ordering.startsWith('-')
                    ? ('descend' as const)
                    : ('ascend' as const)
                  : null,
            }
          : c,
      ),
    [visible, sortField, state.ordering],
  );

  if (error && !rows) {
    return (
      <ErrorState title={t('table.errorTitle')} text={t('table.errorText')} onRetry={onRetry} />
    );
  }

  const handle = (
    pagination: TablePaginationConfig,
    _filters: unknown,
    sorter: SorterResult<T> | SorterResult<T>[],
  ) => {
    const s = Array.isArray(sorter) ? sorter[0] : sorter;
    const field = s?.order ? String(s.columnKey ?? s.field ?? '') : '';
    const ordering = field ? `${s?.order === 'descend' ? '-' : ''}${field}` : '';
    const sizeChanged = pagination.pageSize !== undefined && pagination.pageSize !== state.pageSize;
    onChange({
      page: sizeChanged || ordering !== state.ordering ? 1 : (pagination.current ?? 1),
      pageSize: pagination.pageSize ?? state.pageSize,
      ordering,
    });
  };

  const firstTotal = totals ? shown.findIndex((c) => keyOf(c) in totals.cells) : -1;
  const labelSpan = firstTotal < 0 ? shown.length : firstTotal;
  const footer = totals && (rows?.length ?? 0) > 0 && (
    <Table.Summary.Row>
      {labelSpan > 0 && (
        <Table.Summary.Cell index={0} colSpan={labelSpan}>
          <b>{totals.label}</b>
        </Table.Summary.Cell>
      )}
      {shown.slice(labelSpan).map((c, i) => (
        <Table.Summary.Cell key={keyOf(c)} index={labelSpan + i} align="right">
          {totals.cells[keyOf(c)]}
        </Table.Summary.Cell>
      ))}
    </Table.Summary.Row>
  );

  return (
    <div className="data-table">
      <div className="data-table-tools">
        <Dropdown
          trigger={['click']}
          dropdownRender={() => (
            <div className="column-chooser" role="group" aria-label={t('table.columns')}>
              {columns.map((c) => (
                <div key={keyOf(c)}>
                  <Checkbox
                    checked={!hidden.includes(keyOf(c))}
                    onChange={(e) =>
                      setHidden((h) =>
                        e.target.checked ? h.filter((k) => k !== keyOf(c)) : [...h, keyOf(c)],
                      )
                    }
                  >
                    {c.title as string}
                  </Checkbox>
                </div>
              ))}
            </div>
          )}
        >
          <Button>{t('table.columns')}</Button>
        </Dropdown>
      </div>
      <Table<T>
        aria-label={caption}
        rowKey={rowKey}
        rowSelection={
          selection && {
            selectedRowKeys: selection.keys,
            onChange: selection.onChange,
            preserveSelectedRowKeys: true,
          }
        }
        columns={shown}
        dataSource={rows ?? []}
        loading={{ spinning: loading, 'aria-label': t('loading') } as never}
        scroll={{ x: 'max-content' }}
        // no "nothing found" while the rows are still on their way
        locale={{
          emptyText: loading ? ' ' : <EmptyState title={emptyTitle} text={emptyText} />,
        }}
        pagination={{
          current: state.page,
          pageSize: state.pageSize,
          total,
          showSizeChanger: {
            options: [10, 25, 50, 100].map((n) => ({
              value: n,
              label: t('table.perPage', { size: digits(n) }),
            })),
          },
          // BUG-008: every number of the pager follows the language
          showTotal: (n) => digits(t('table.total', { count: n })),
          itemRender: (page, type, element) => (type === 'page' ? <a>{digits(page)}</a> : element),
        }}
        onChange={handle}
        summary={footer ? () => footer : undefined}
        onRow={
          onRowClick
            ? (row) => ({ onClick: () => onRowClick(row), style: { cursor: 'pointer' } })
            : undefined
        }
      />
      {error ? (
        <ErrorState title={t('table.errorTitle')} text={t('table.errorText')} onRetry={onRetry} />
      ) : null}
    </div>
  );
}

export const initialTable = (pageSize = 25): TableState => ({ page: 1, pageSize, ordering: '' });
