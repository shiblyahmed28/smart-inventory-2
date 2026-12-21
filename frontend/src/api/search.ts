import { useStockQuery } from './inventory';

// The header search (docs/API.md, sub-phase 8.6).

export type SearchType = 'items' | 'units' | 'lots' | 'documents' | 'locations';

export interface SearchHit {
  path: string;
  code: string;
  name_en: string;
  name_bn: string;
  note: string;
}

export const MIN_SEARCH = 2;

export const useSearch = (term: string) =>
  useStockQuery<{ groups: { type: SearchType; results: SearchHit[] }[] }>(
    'search',
    '/api/v1/search/',
    { q: term },
    term.length >= MIN_SEARCH,
  );
