import { useInfiniteQuery } from '@tanstack/react-query';
import { apiFetch } from './client';
import { useActiveOrganizationId } from './organization';

interface CursorPage<T> {
  next: string | null;
  results: T[];
}

export type CursorParams = Record<string, string | undefined>;

const cursorOf = (next: string | null): string | undefined =>
  next
    ? (new URL(next, window.location.origin).searchParams.get('cursor') ?? undefined)
    : undefined;

/** A cursor-paginated list (newest first, "load more"): audit entries, login events, sessions. */
export function useCursorList<T>(key: string, path: string, params: CursorParams = {}) {
  const org = useActiveOrganizationId();
  const query = Object.fromEntries(Object.entries(params).filter(([, v]) => v));
  const result = useInfiniteQuery({
    queryKey: [key, org, 'cursor', path, query],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      apiFetch<CursorPage<T>>(path, { query: { ...query, cursor: pageParam }, signal }),
    getNextPageParam: (last) => cursorOf(last.next),
    meta: { silent: true },
  });
  return { ...result, rows: result.data?.pages.flatMap((p) => p.results) };
}
