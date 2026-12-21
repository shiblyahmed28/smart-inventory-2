import { useState } from 'react';
import { initialTable } from './DataTable';
import type { TableState } from './DataTable';

/** Paging, sorting, search and page-specific filters of one list page, with a reset. */
export function useListState<F extends Record<string, string | undefined>>(
  initialFilters: F,
  initialSearch = '',
) {
  const [table, setTable] = useState<TableState>(initialTable());
  const [search, setSearch] = useState(initialSearch);
  const [filters, setFilters] = useState<F>(initialFilters);
  return {
    table,
    setTable,
    search,
    filters,
    setSearch: (value: string) => {
      setSearch(value);
      setTable((t) => ({ ...t, page: 1 }));
    },
    setFilter: (key: keyof F, value: string | undefined) => {
      setFilters((f) => ({ ...f, [key]: value }));
      setTable((t) => ({ ...t, page: 1 }));
    },
    reset: () => {
      setSearch('');
      setFilters(initialFilters);
      setTable(initialTable());
    },
    params: {
      page: table.page,
      page_size: table.pageSize,
      ordering: table.ordering || undefined,
      search: search || undefined,
      ...filters,
    },
  };
}
