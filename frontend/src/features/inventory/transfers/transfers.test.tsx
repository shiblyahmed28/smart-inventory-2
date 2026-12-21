import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { Route, Routes } from 'react-router';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { ageDays } from './common';
import InTransitPage from './InTransitPage';
import TransferPage from './TransferPage';
import TransfersPage from './TransfersPage';

const SLOW = { timeout: 8000 };
const get = (path: string, body: object, status = 200) =>
  http.get(`*/api/v1/${path}`, () => HttpResponse.json(body, { status }));

const transfer = (over = {}) => ({
  id: 't1',
  number: 'TRF-2026-000001',
  state: 'DISPATCHED',
  source_warehouse: 'w1',
  source_warehouse_code: 'WH-A',
  destination_warehouse: 'w2',
  destination_warehouse_code: 'WH-B',
  reference_no: 'CH-5',
  remarks: '',
  version: 2,
  created_at: '2026-12-01T04:00:00Z',
  created_by_name: 'Abul',
  approved_at: null,
  approved_by_name: null,
  dispatched_at: '2026-12-02T04:00:00Z',
  ...over,
});
const line = {
  id: 'ln1',
  line_no: 1,
  item: 'i1',
  item_code: 'ICT-0001',
  item_name_en: 'Laptop',
  item_name_bn: 'ল্যাপটপ',
  qty: '10.000000',
  uom: 'u1',
  uom_code: 'PCS',
  base_qty: '10.000000',
  from_location: 'l1',
  from_location_code: 'A-01',
  lot: null,
  lot_number: '',
  unit: null,
  oid: null,
  dispatched: '10.000000',
  received: '6.000000',
  returned: '0.000000',
  written_off: '0.000000',
  outstanding: '4.000000',
};
const detail = (over = {}) => ({
  ...transfer(over),
  lines: [line],
  history: [
    {
      transaction: 'x1',
      number: 'TRD-1',
      kind: 'DISPATCH',
      state: 'POSTED',
      posted_at: '2026-12-02T04:00:00Z',
    },
  ],
  warnings: [],
});

function serve(codes: string[], warehouses?: string[]) {
  serveMe(
    meFixture({
      permissions: codes.map((c) =>
        perm(c, warehouses ? { everything: false, warehouse_ids: warehouses } : {}),
      ),
    }),
  );
  server.use(
    get('stock-transfers/', page([transfer()])),
    get('stock-transfers/t1/', detail()),
    get('stock-transfers/in-transit/', []),
    get('warehouses/', page([])),
    get('warehouses/w2/locations/', []),
  );
}

const at = (path: string) =>
  renderApp(
    <Routes>
      <Route path="/transfers" element={<TransfersPage />} />
      <Route path="/transfers/in-transit" element={<InTransitPage />} />
      <Route path="/transfers/:id" element={<TransferPage />} />
    </Routes>,
    path,
  );

describe('transfer screens', () => {
  it('counts whole days on the road', () => {
    const now = new Date('2026-12-05T03:00:00Z').getTime();
    expect(ageDays('2026-12-02T04:00:00Z', now)).toBe(2);
    expect(ageDays('2026-12-06T04:00:00Z', now)).toBe(0);
  });

  it('lists transfers and offers a new one only to someone who may write one', async () => {
    serve(['inventory.stock.view']);
    at('/transfers');
    expect(await screen.findByText('CH-5', {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New transfer' })).not.toBeInTheDocument();
  });

  it('says when nothing is on the road, and offers a retry on an error', async () => {
    serve(['inventory.stock.view']);
    const first = at('/transfers/in-transit');
    expect(await screen.findByText('Nothing is on the road', {}, SLOW)).toBeInTheDocument();
    first.unmount();
    server.use(get('stock-transfers/in-transit/', { error: { code: 'x', message: 'x' } }, 500));
    at('/transfers/in-transit');
    expect(await screen.findByRole('button', { name: 'Try again' }, SLOW)).toBeInTheDocument();
  });

  it('gives the destination the receipt and the source nothing', async () => {
    serve(['inventory.stock.view', 'inventory.transfer.receive'], ['w1']);
    const source = at('/transfers/t1');
    expect(await screen.findByText('TRD-1', {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Receive' })).not.toBeInTheDocument();
    source.unmount();
    serve(['inventory.stock.view', 'inventory.transfer.receive'], ['w2']);
    at('/transfers/t1');
    expect(await screen.findByRole('button', { name: 'Receive' }, SLOW)).toBeInTheDocument();
  });

  it('offers Approve on a draft to someone who may approve but not write one', async () => {
    serve(['inventory.stock.view', 'inventory.transfer.approve']);
    server.use(get('stock-transfers/t1/', detail({ state: 'DRAFT', dispatched_at: null })));
    at('/transfers/t1');
    expect(await screen.findByRole('button', { name: 'Approve' }, SLOW)).toBeInTheDocument();
  });

  it('does not offer to edit a draft that was already sent once', async () => {
    serve(['inventory.stock.view', 'inventory.transfer.create', 'inventory.transfer.dispatch']);
    server.use(get('stock-transfers/t1/', detail({ state: 'DRAFT', dispatched_at: null })));
    at('/transfers/t1');
    expect(await screen.findByText('TRD-1', {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save draft' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Dispatch' })).toBeInTheDocument();
  });

  it('sends the quantity that arrived, and leaves out a line entered as 0', async () => {
    serve(['inventory.stock.view', 'inventory.transfer.receive']);
    const sent: unknown[] = [];
    server.use(
      http.post('*/api/v1/stock-transfers/t1/receive/', async ({ request }) => {
        sent.push(await request.json());
        return HttpResponse.json(detail());
      }),
    );
    at('/transfers/t1');
    await userEvent.click(await screen.findByRole('button', { name: 'Receive' }, SLOW));
    const ok = screen.getByRole('button', { name: 'Record receipt' });
    const arrived = screen.getByLabelText('Quantity arrived');
    await userEvent.type(arrived, '0');
    expect(ok).toBeDisabled();
    await userEvent.clear(arrived);
    await userEvent.type(arrived, '3');
    await userEvent.click(ok);
    await waitFor(() => expect(sent).toEqual([{ lines: [{ line: 'ln1', qty: '3' }] }]), SLOW);
  });
});

describe('a transfer of other warehouses', () => {
  it('reads as not found, with nothing to retry', async () => {
    serve(['inventory.stock.view']);
    server.use(get('stock-transfers/zz/', { error: { code: 'not_found', message: 'x' } }, 404));
    at('/transfers/zz');
    expect(await screen.findByText('Transfer not found', {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });
});
