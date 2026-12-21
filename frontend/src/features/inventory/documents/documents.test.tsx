import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { Route, Routes } from 'react-router';
import { CapacityMeter } from '@/features/warehouses/CapacityMeter';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import DocumentPage from './DocumentPage';
import DocumentsPage from './DocumentsPage';
import { emptyLine, ready, toBody, totalQty } from './lines';

const SLOW = { timeout: 8000 };
const statuses = [
  { id: 'av', code: 'AVAILABLE', name_en: 'Available', name_bn: '', available_for_issue: true },
  { id: 'ret', code: 'RETURNED', name_en: 'Returned', name_bn: '', available_for_issue: false },
];
const get = (path: string, body: object, status = 200) =>
  http.get(`*/api/v1/${path}`, () => HttpResponse.json(body, { status }));

const row = (over = {}) => ({
  id: 'd1',
  state: 'DRAFT',
  number: '',
  warehouse: 'w1',
  warehouse_code: 'WH-A',
  supplier: null,
  supplier_name_en: null,
  supplier_name_bn: null,
  counterparty: null,
  counterparty_name_en: null,
  counterparty_name_bn: null,
  reason_code: '',
  reference_no: 'CH-77',
  purpose: '',
  remarks: '',
  transaction: null,
  reversed: false,
  total_value: null,
  version: 3,
  created_at: '2026-12-01T04:00:00Z',
  created_by_name: 'Nazrul Islam',
  posted_at: null,
  ...over,
});
const line = (over = {}) => ({
  id: 'ln1',
  line_no: 1,
  item: 'i1',
  item_code: 'ICT-0001',
  item_name_en: 'Laptop',
  item_name_bn: 'ল্যাপটপ',
  tracking_mode: 'BULK',
  qty: '5.000000',
  uom: 'u1',
  uom_code: 'PCS',
  location: 'l1',
  location_code: 'A-01',
  status: null,
  status_code: null,
  to_status: null,
  to_status_code: null,
  direction: 'IN',
  lot: null,
  lot_no: '',
  lot_number: '',
  mfg_date: null,
  expiry_date: null,
  unit: null,
  oid: null,
  serial_no: '',
  unit_cost: null,
  available: null,
  waiting: null,
  remarks: '',
  ...over,
});

function serve(codes: string[], documents: object[] = [row()]) {
  serveMe(meFixture({ permissions: codes.map((c) => perm(c)) }));
  server.use(
    get('inventory-statuses/', statuses),
    get('adjustment-reasons/', []),
    get('warehouses/', page([{ id: 'w1', code: 'WH-A', name_en: 'Store', is_active: true }])),
    get('warehouses/w1/locations/', []),
    get('items/', page([])),
    get('items/i1/', {
      id: 'i1',
      sku: 'ICT-0001',
      name_en: 'Laptop',
      base_uom: 'u1',
      tracking_mode: 'BULK',
    }),
    get('uoms/', page([{ id: 'u1', code: 'PCS' }])),
    get('uom-conversions/', page([])),
    get('parties/', page([])),
    get('suppliers/', page([])),
    get('attachments/', page([])),
    get('returns/', page(documents)),
    get('stock-in/', page(documents)),
  );
}

const at = (path: string) =>
  renderApp(
    <Routes>
      <Route path="/stock-in" element={<DocumentsPage />} />
      <Route path="/stock-out/new" element={<DocumentPage />} />
      <Route path="/stock-in/:id" element={<DocumentPage />} />
      <Route path="/returns/:id" element={<DocumentPage />} />
    </Routes>,
    path,
  );

describe('document lines', () => {
  it('sends only what the kind of document takes', () => {
    const filled = { ...emptyLine(), item: 'i1', location: 'l1', qty: '2', unit_cost: '7' };
    expect(toBody('stock-out', filled, statuses)).toEqual({
      item: 'i1',
      qty: '2',
      location: 'l1',
    });
    expect(toBody('stock-in', filled, statuses)).toMatchObject({ unit_cost: '7' });
    expect(toBody('returns', filled, statuses)).toMatchObject({ status: 'ret' });
  });

  it('needs a place for an issue but not for a receipt, and a quantity above zero', () => {
    const noPlace = { ...emptyLine(), item: 'i1', qty: '1' };
    expect(ready('stock-in', noPlace)).toBe(true);
    expect(ready('stock-out', noPlace)).toBe(false);
    expect(ready('stock-in', { ...noPlace, qty: '0.0' })).toBe(false);
  });
});

describe('document screens', () => {
  it('lists documents and offers a new one only to someone who may make it', async () => {
    serve(['inventory.stock.view']);
    at('/stock-in');
    expect(await screen.findByText('CH-77', {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New stock in' })).not.toBeInTheDocument();
  });

  it('says when there are none, and shows a retry when the list cannot be read', async () => {
    serve(['inventory.stock.view', 'inventory.stock_in.post'], []);
    const { unmount } = at('/stock-in');
    expect(await screen.findByText('No documents yet', {}, SLOW)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'New stock in' })).toBeInTheDocument();
    unmount();
    server.use(get('stock-in/', { error: { code: 'server_error', message: 'x' } }, 500));
    at('/stock-in');
    expect(await screen.findByRole('button', { name: 'Try again' }, SLOW)).toBeInTheDocument();
  });

  it('cannot save or post an empty new document', async () => {
    serve(['inventory.stock.view', 'inventory.stock_out.post']);
    at('/stock-out/new');
    expect(await screen.findByRole('button', { name: 'Post' }, SLOW)).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Save draft' })).toBeDisabled();
  });

  it('posts an unchanged draft once, however often Post is clicked', async () => {
    serve(['inventory.stock.view', 'inventory.stock_in.post']);
    const seen: (string | null)[] = [];
    server.use(
      get('stock-in/d1/', { ...row(), lines: [line()], warnings: [] }),
      http.post('*/api/v1/stock-in/d1/post/', async ({ request }) => {
        seen.push(request.headers.get('If-Match'));
        await new Promise((done) => setTimeout(done, 200));
        return HttpResponse.json({
          ...row({ state: 'POSTED', number: 'GRN-1' }),
          lines: [line()],
          warnings: [],
        });
      }),
    );
    at('/stock-in/d1');
    const post = await screen.findByRole('button', { name: 'Post' }, SLOW);
    await waitFor(() => expect(post).toBeEnabled(), SLOW);
    await userEvent.dblClick(post);
    await waitFor(() => expect(seen).toEqual(['"3"']), SLOW);
  });

  it('offers inspection only while returned stock waits', async () => {
    serve(['inventory.stock.view', 'inventory.return.post']);
    const posted = row({ state: 'POSTED', number: 'RTN-1' });
    server.use(
      get('returns/d1/', { ...posted, lines: [line({ waiting: '2.000000' })], warnings: [] }),
    );
    at('/returns/d1');
    await userEvent.click(await screen.findByRole('button', { name: 'Inspect' }, SLOW));
    expect(await screen.findByText('Waiting: 2', {}, SLOW)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Record inspection' })).toBeDisabled();
  });
});

describe('draft totals', () => {
  const at1 = (qty: string, uom = 'u1', item = 'i1') => ({ ...emptyLine(), item, uom, qty });

  it('adds quantities of one unit and refuses to add different ones', () => {
    expect(totalQty([at1('0.1'), at1('0.2'), at1('')])).toBe('0.3');
    expect(totalQty([at1('12'), at1('1.5')])).toBe('13.5');
    expect(totalQty([at1('1'), at1('1', 'u2')])).toBeNull();
    expect(totalQty([at1('1', ''), at1('1', '', 'i2')])).toBeNull();
    expect(totalQty([at1('')])).toBeNull();
  });
});

describe('CapacityMeter', () => {
  it('shows the share used, caps the bar at full and says when the use is unknown', () => {
    const first = renderApp(
      <CapacityMeter
        label="Quantity"
        measure={{ capacity: '20', used: '25', uom_code: 'x' }}
        unit="PCS"
      />,
    );
    expect(screen.getByRole('meter', { name: 'Quantity' })).toHaveAttribute('aria-valuenow', '100');
    expect(screen.getByText('125%')).toBeInTheDocument();
    first.unmount();
    renderApp(
      <CapacityMeter
        label="Weight"
        measure={{ capacity: '50', used: null, uom_code: 'kg' }}
        unit="kg"
      />,
    );
    expect(screen.queryByRole('meter')).not.toBeInTheDocument();
    expect(screen.getByText(/Use is not known/)).toBeInTheDocument();
  });
});

describe('a document of another warehouse', () => {
  it('reads as not found, with nothing to retry', async () => {
    server.use(get('stock-in/zz/', { error: { code: 'not_found', message: 'x' } }, 404));
    at('/stock-in/zz');
    expect(await screen.findByText('Document not found')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });
});
