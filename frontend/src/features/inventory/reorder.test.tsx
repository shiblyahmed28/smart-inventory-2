import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import ReorderPage from './ReorderPage';

const SLOW = { timeout: 8000 };
const row = {
  id: 'r1',
  item: 'i1',
  item_code: 'CAB-0001',
  item_name_en: 'Cable',
  item_name_bn: 'ক্যাবল',
  uom_code: 'M',
  warehouse: 'w1',
  warehouse_code: 'WH-A',
  state: 'OPEN',
  available_at_trigger: '4.000000',
  reorder_point: '5.000000',
  reorder_qty: null,
  created_at: '2026-12-01T04:00:00Z',
  acknowledged_at: null,
  acknowledged_by_name: null,
  resolved_at: null,
};

function serve(codes: string[], rows: object[] = [row]) {
  serveMe(meFixture({ permissions: codes.map((c) => perm(c)) }));
  server.use(
    http.get('*/api/v1/reorder-events/', () => HttpResponse.json(page(rows))),
    http.get('*/api/v1/warehouses/', () => HttpResponse.json(page([]))),
  );
}

describe('reorder warnings', () => {
  it('lets somebody with the permission acknowledge', async () => {
    serve(['inventory.stock.view', 'inventory.reorder.acknowledge']);
    let called = 0;
    server.use(
      http.post('*/api/v1/reorder-events/r1/acknowledge/', () => {
        called += 1;
        return HttpResponse.json({ ...row, state: 'ACKNOWLEDGED' });
      }),
    );
    renderApp(<ReorderPage />, '/reorder-events');
    await userEvent.click(await screen.findByRole('button', { name: 'Acknowledge' }, SLOW));
    await waitFor(() => expect(called).toBe(1), SLOW);
  });

  it('shows no button without it, and says when nothing is low', async () => {
    serve(['inventory.stock.view']);
    const first = renderApp(<ReorderPage />, '/reorder-events');
    expect(await screen.findByText('CAB-0001', {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Acknowledge' })).not.toBeInTheDocument();
    first.unmount();
    serve(['inventory.stock.view'], []);
    renderApp(<ReorderPage />, '/reorder-events');
    expect(await screen.findByText('Nothing is running low', {}, SLOW)).toBeInTheDocument();
  });
});
