import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { OpeningStockPage } from './OpeningStockPage';

const SLOW = { timeout: 8000 };
const warehouse = { id: 'w1', code: 'WH-A', name_en: 'Store', name_bn: '', is_active: true };

function serve(warehouses: object[] = [warehouse], codes = ['inventory.opening.post']) {
  serveMe(meFixture({ permissions: codes.map((c) => perm(c)) }));
  server.use(
    http.get('*/api/v1/warehouses/', () => HttpResponse.json(page(warehouses))),
    http.get('*/api/v1/items/', () => HttpResponse.json(page([]))),
    http.get('*/api/v1/uoms/', () => HttpResponse.json(page([]))),
    http.get('*/api/v1/uom-conversions/', () => HttpResponse.json(page([]))),
  );
}

describe('OpeningStockPage', () => {
  it('cannot post until a warehouse and every line are filled in', async () => {
    serve();
    renderApp(<OpeningStockPage />);
    const post = await screen.findByRole('button', { name: 'Post opening stock' }, SLOW);
    expect(post).toBeDisabled();
    expect(screen.getByTestId('opening-line-1')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Add line' }));
    expect(screen.getByTestId('opening-line-2')).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole('button', { name: 'Remove line' })[0]!);
    await waitFor(() => expect(screen.queryByTestId('opening-line-2')).not.toBeInTheDocument());
  });

  it('offers the Excel import only to someone who may import', async () => {
    serve([warehouse], ['inventory.opening.post', 'imports.job.run']);
    renderApp(<OpeningStockPage />);
    expect(await screen.findByRole('link', { name: 'Import from Excel' }, SLOW)).toHaveAttribute(
      'href',
      '/admin/imports?entity=OPENING_STOCK',
    );
  });

  it('says so when there is no warehouse', async () => {
    serve([]);
    renderApp(<OpeningStockPage />);
    expect(await screen.findByText('No warehouse yet', {}, SLOW)).toBeInTheDocument();
  });

  it('shows an error with a retry when the warehouses cannot be read', async () => {
    serve();
    server.use(
      http.get('*/api/v1/warehouses/', () =>
        HttpResponse.json({ error: { code: 'server_error', message: 'x' } }, { status: 500 }),
      ),
    );
    renderApp(<OpeningStockPage />);
    expect(
      await screen.findByText('The warehouses could not be loaded.', {}, SLOW),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });
});
