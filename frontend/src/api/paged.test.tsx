import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import type { ReactNode } from 'react';
import { server } from '@/test/server';
import { useAllRows } from './paged';

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>
);

describe('useAllRows', () => {
  it('reads every page, not only the first', async () => {
    const asked: string[] = [];
    server.use(
      http.get('*/api/v1/things/', ({ request }) => {
        const page = new URL(request.url).searchParams.get('page') ?? '1';
        asked.push(page);
        const next = page === '3' ? null : 'more';
        return HttpResponse.json({ count: 3, next, previous: null, results: [{ id: page }] });
      }),
    );
    const { result } = renderHook(() => useAllRows<{ id: string }>('things', '/api/v1/things/'), {
      wrapper,
    });
    await waitFor(() => expect(result.current.data).toBeDefined());
    expect(result.current.data?.results.map((row) => row.id)).toEqual(['1', '2', '3']);
    expect(asked).toEqual(['1', '2', '3']);
  });
});
