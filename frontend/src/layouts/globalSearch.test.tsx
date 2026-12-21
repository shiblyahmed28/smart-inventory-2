import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { Route, Routes } from 'react-router';
import { server } from '@/test/server';
import { renderApp } from '@/test/render';
import { GlobalSearch } from './GlobalSearch';

const open = () =>
  renderApp(
    <Routes>
      <Route path="/" element={<GlobalSearch />} />
      <Route path="/items/:id" element={<p>The item page</p>} />
    </Routes>,
    '/',
  );

describe('global search', () => {
  it('asks from two letters on, groups the results and opens one', async () => {
    const asked: string[] = [];
    server.use(
      http.get('*/api/v1/search/', ({ request }) => {
        asked.push(new URL(request.url).searchParams.get('q') ?? '');
        return HttpResponse.json({
          groups: [
            {
              type: 'items',
              results: [
                { path: '/items/i1', code: 'PEN-1', name_en: 'Pen', name_bn: 'কলম', note: '' },
              ],
            },
          ],
        });
      }),
    );
    open();
    const box = screen.getByRole('combobox', { name: 'Search' });
    await userEvent.type(box, 'P');
    await userEvent.type(box, 'en');
    expect(await screen.findByText('Items')).toBeInTheDocument();
    expect(asked).not.toContain('P');
    // the keyboard (arrows, Enter) is antd's and needs a real browser: e2e/search-phase8.spec.ts
    await userEvent.click(screen.getByText('PEN-1'));
    expect(await screen.findByText('The item page')).toBeInTheDocument();
  });

  it('says when nothing is found', async () => {
    server.use(http.get('*/api/v1/search/', () => HttpResponse.json({ groups: [] })));
    open();
    await userEvent.type(screen.getByRole('combobox', { name: 'Search' }), 'zzz');
    await waitFor(() => expect(screen.getByText('Nothing found')).toBeInTheDocument());
  });
});
