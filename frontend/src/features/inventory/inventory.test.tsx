import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { Route, Routes } from 'react-router';
import { QtyInput } from '@/components/QtyInput';
import { formatMoney, formatQty, multiplyDecimals, roundDecimal } from '@/i18n/decimal';
import i18n from '@/i18n';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import type { StockRow } from '@/api/inventory';
import { ItemLedgerTab, ItemStockTab } from './ItemTabs';
import { UnitsDrawer } from './UnitsDrawer';
import LedgerPage from './LedgerPage';
import LotsPage from './LotsPage';
import StockPage from './StockPage';
import TransactionPage from './TransactionPage';
import UnitPage from './UnitPage';

const SLOW = { timeout: 5000 };
const json = (path: string, body: object | unknown[], status = 200) =>
  http.get(`*${path}`, () => HttpResponse.json(body, { status }));

const names = { item: 'i1', item_code: 'ICT-0001', item_name_en: 'Laptop', item_name_bn: 'ল্যাপটপ' };
const stockRow = (over = {}) => ({
  ...names,
  tracking_mode: 'SERIALIZED',
  uom_code: 'PCS',
  warehouse: 'w1',
  warehouse_code: 'WH-A',
  location: 'l1',
  location_code: 'A-01',
  lot: null,
  lot_no: null,
  expiry_date: null,
  status: 's1',
  status_code: 'AVAILABLE',
  on_hand: '1500.000000',
  reserved: '2.500000',
  available: '1497.500000',
  value: '1847350.000000',
  ...over,
});
const totals = {
  on_hand: '123456.000000',
  reserved: '0.000000',
  available: '123456.000000',
  value: '1847350.000000',
  states: {
    unrestricted: '123456.000000',
    reserved: '0.000000',
    quality_inspection: '0.000000',
    blocked: '0.000000',
    returns: '0.000000',
    in_transfer: '0.000000',
  },
};
const txn = (over = {}) => ({
  id: 't1',
  number: 'GRN-2026-000001',
  txn_type: 'RECEIPT',
  state: 'POSTED',
  warehouse: 'w1',
  warehouse_code: 'WH-A',
  counterparty_name_en: 'Dhaka Stationery House',
  counterparty_name_bn: null,
  reason_code: '',
  remarks: '',
  source_doc_type: '',
  reverses: null,
  reverses_number: null,
  reversed_by: null,
  reversed_by_number: null,
  posted_at: '2026-12-01T04:00:00Z',
  posted_by_name: 'Nazrul Islam',
  total_value: '1000.000000',
  lines: [
    {
      ...names,
      id: 'ln1',
      line_no: 1,
      qty: '10.000000',
      uom_code: 'PCS',
      lot_no: null,
      unit: null,
      oid: null,
      from_location_code: null,
      to_location_code: 'A-01',
      from_status_code: null,
      to_status_code: 'AVAILABLE',
      cascaded: false,
    },
  ],
  movements: [],
  ...over,
});

const signedIn = (...codes: string[]) =>
  serveMe(meFixture({ permissions: codes.map((c) => perm(c)) }));

const masters = () =>
  server.use(json('/api/v1/warehouses/', page([])), json('/api/v1/categories/tree/', []));

describe('decimal strings', () => {
  it('group the Bangladeshi way, keep every digit and follow the language', () => {
    expect(formatMoney('1847350.000000', 'en')).toBe('৳18,47,350.00');
    expect(formatMoney('1847350', 'bn')).toBe('৳১৮,৪৭,৩৫০.০০');
    expect(formatMoney('-0.005', 'en')).toBe('-৳0.01');
    expect(formatQty('123456789012.345600', 'en')).toBe('1,23,45,67,89,012.3456');
    expect(formatQty('-1500.000000', 'bn')).toBe('-১,৫০০');
    expect(roundDecimal('999999999999999.995', 2)).toBe('1000000000000000.00');
    expect(multiplyDecimals('3', '0.1')).toBe('0.300000');
    expect(multiplyDecimals('x', '2')).toBeNull();
  });

  it('QtyInput keeps what was typed as a string and shows it in the base unit', async () => {
    const changes: unknown[] = [];
    const units = [
      { id: 'box', code: 'BOX', factor: '5' },
      { id: 'ream', code: 'REAM', factor: '1' },
    ];
    renderApp(
      <QtyInput
        units={units}
        baseCode="REAM"
        value={{ qty: '1.5', uom: 'box' }}
        onChange={(v) => changes.push(v)}
      />,
    );
    expect(screen.getByText('= 7.5 REAM')).toBeInTheDocument();
    const box = screen.getByRole('textbox', { name: 'Quantity' });
    await userEvent.type(box, 'a'); // not a digit: ignored
    expect(changes).toEqual([]);
    await userEvent.type(box, '2');
    expect(changes).toEqual([{ qty: '1.52', uom: 'box' }]);
  });
});

describe('stock enquiry', () => {
  it('shows rows and totals, in English and then in Bangla digits', async () => {
    signedIn('inventory.stock.view');
    masters();
    server.use(json('/api/v1/stock/', { ...page([stockRow()]), totals }));
    renderApp(<StockPage />, '/stock');
    const table = await screen.findByRole('table', { name: 'Stock enquiry' });
    expect(await within(table).findAllByText('৳18,47,350.00', {}, SLOW)).toHaveLength(2); // row and total
    expect(within(table).getByText('1,497.5')).toBeInTheDocument();
    // the totals are the footer of the same table, under their own columns
    expect(within(table).getAllByText('1,23,456', { selector: 'tfoot td .num' })).toHaveLength(2); // on hand, available
    expect(within(table).getByText('Total (warehouses in scope)')).toBeInTheDocument();
    // no permission to export reports: no button (the report screens' tests cover the button itself)
    expect(screen.queryByRole('button', { name: 'Export' })).not.toBeInTheDocument();
    await i18n.changeLanguage('bn');
    expect(await within(table).findAllByText('৳১৮,৪৭,৩৫০.০০')).toHaveLength(2);
  });

  const dimension = (code: string, over = {}) => ({
    id: code,
    code,
    name_en: code,
    name_bn: null,
    sort: 0,
    is_active: true,
    is_default: false,
    ...over,
  });

  it('shows no pool or grade while the organization only has the defaults (CR-101)', async () => {
    signedIn('inventory.stock.view');
    masters();
    let asked = 0;
    server.use(
      http.get('*/api/v1/stock-pools/', () => {
        asked += 1;
        return HttpResponse.json(
          page([
            dimension('GENERAL', { is_default: true }),
            dimension('OLD', { is_active: false }),
          ]),
        );
      }),
      json('/api/v1/stock-grades/', page([dimension('STANDARD', { is_default: true })])),
      json('/api/v1/stock/', {
        ...page([stockRow({ pool_code: 'GENERAL', grade_code: 'STANDARD' })]),
        totals,
      }),
    );
    renderApp(<StockPage />, '/stock');
    const table = await screen.findByRole('table', { name: 'Stock enquiry' });
    await within(table).findByText('1,497.5', {}, SLOW);
    await waitFor(() => expect(asked).toBeGreaterThan(0));
    expect(within(table).queryByRole('columnheader', { name: 'Pool' })).not.toBeInTheDocument();
    expect(within(table).queryByRole('columnheader', { name: 'Grade' })).not.toBeInTheDocument();
    expect(within(table).queryByText('GENERAL')).not.toBeInTheDocument();
  });

  it('shows the pool once a second one is active, with the totals still in their columns', async () => {
    signedIn('inventory.stock.view');
    masters();
    server.use(
      json(
        '/api/v1/stock-pools/',
        page([dimension('GENERAL', { is_default: true }), dimension('PETTY')]),
      ),
      json('/api/v1/stock-grades/', page([dimension('STANDARD', { is_default: true })])),
      json('/api/v1/stock/', {
        ...page([stockRow({ pool_code: 'PETTY', grade_code: 'STANDARD' })]),
        totals,
      }),
    );
    renderApp(<StockPage />, '/stock');
    const table = await screen.findByRole('table', { name: 'Stock enquiry' });
    expect(await within(table).findByText('PETTY', {}, SLOW)).toBeInTheDocument();
    expect(within(table).queryByRole('columnheader', { name: 'Grade' })).not.toBeInTheDocument();
    const spanned = (cells: NodeListOf<HTMLTableCellElement>) =>
      [...cells].reduce((sum, cell) => sum + cell.colSpan, 0);
    expect(spanned(table.querySelectorAll('tfoot td'))).toBe(
      spanned(table.querySelectorAll('thead th')),
    );
  });

  it('hides a value the reader may not see and drills down to the units', async () => {
    signedIn('inventory.stock.view');
    masters();
    server.use(
      json('/api/v1/stock/', {
        ...page([stockRow({ value: null })]),
        totals: { ...totals, value: null },
      }),
      json(
        '/api/v1/units/',
        page([{ id: 'u9', oid: 'INV-2026-000001', serial_no: 'SN1', parent_oid: null, ...names }]),
      ),
    );
    renderApp(<StockPage />, '/stock');
    await userEvent.click(await screen.findByRole('button', { name: 'Units' }, SLOW));
    expect(await screen.findByRole('link', { name: 'INV-2026-000001' })).toHaveAttribute(
      'href',
      '/stock/units/u9',
    );
    expect(screen.queryByText(/৳\d/)).not.toBeInTheDocument(); // the column heading has the sign
  });

  it('saves a filter under a name in the preferences', async () => {
    signedIn('inventory.stock.view');
    masters();
    let saved: unknown;
    server.use(
      json('/api/v1/stock/', { ...page([]), totals }),
      http.patch('*/api/v1/me/preferences/', async ({ request }) => {
        saved = await request.json();
        return HttpResponse.json({ ...meFixture().preferences, ...(saved as object) });
      }),
    );
    renderApp(<StockPage />, '/stock');
    expect(await screen.findByText('No stock found', {}, SLOW)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('checkbox', { name: 'Include empty rows' }));
    await userEvent.click(screen.getByRole('button', { name: 'Save filter' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByRole('textbox'), 'All rows');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(saved).toEqual({
        saved_filters: { stock: [{ name: 'All rows', filters: { include_zero: 'true' } }] },
      }),
    );
  });

  it('applies a saved filter, search text included', async () => {
    const saved_filters = {
      stock: [
        { name: 'Pens', filters: { search: 'pen' } },
        { name: 'Paper', filters: { search: 'paper' } },
      ],
    };
    serveMe(
      meFixture({
        permissions: [perm('inventory.stock.view')],
        preferences: { ...meFixture().preferences, saved_filters },
      }),
    );
    masters();
    server.use(json('/api/v1/stock/', { ...page([]), totals }));
    renderApp(<StockPage />, '/stock');
    const box = await screen.findByRole('searchbox', { name: 'Search item, SKU or name' });
    for (const [name, text] of [
      ['Pens', 'pen'],
      ['Paper', 'paper'],
    ] as const) {
      await userEvent.click(await screen.findByRole('combobox', { name: 'Saved filters' }, SLOW));
      await userEvent.click(await screen.findByTitle(name));
      await waitFor(() => expect(box).toHaveValue(text));
    }
  });

  it('shows its own error state', async () => {
    signedIn('inventory.stock.view');
    masters();
    server.use(json('/api/v1/stock/', {}, 500));
    renderApp(<StockPage />, '/stock');
    expect(await screen.findByRole('button', { name: /retry|try again/i }, SLOW)).toBeVisible();
  });
});

const openTxn = () =>
  renderApp(
    <Routes>
      <Route path="/stock/transactions/:id" element={<TransactionPage />} />
    </Routes>,
    '/stock/transactions/t1',
  );

describe('transaction detail', () => {
  it('reverses only after a reason and the typed number, with an Idempotency-Key', async () => {
    signedIn('inventory.stock.view', 'inventory.transaction.reverse');
    let sent: { reason: string } | undefined;
    let key: string | null = null;
    server.use(
      json('/api/v1/transactions/t1/', txn()),
      http.post('*/api/v1/transactions/t1/reverse/', async ({ request }) => {
        key = request.headers.get('Idempotency-Key');
        sent = (await request.json()) as { reason: string };
        return HttpResponse.json(txn({ number: 'REV-1', warnings: [] }), { status: 201 });
      }),
    );
    openTxn();
    await userEvent.click(await screen.findByRole('button', { name: 'Reverse' }, SLOW));
    const dialog = await screen.findByRole('dialog');
    const ok = within(dialog).getByRole('button', { name: 'Reverse' });
    const typed = within(dialog).getByRole('textbox', { name: /GRN-2026-000001/ });
    await userEvent.type(typed, 'GRN-2026-000001');
    expect(ok).toBeDisabled(); // no reason yet
    await userEvent.type(
      within(dialog).getByRole('textbox', { name: 'Reason for the reversal' }),
      'Wrong quantity',
    );
    await userEvent.clear(typed);
    expect(ok).toBeDisabled(); // no confirmation
    await userEvent.type(typed, 'GRN-2026-000001');
    await userEvent.click(ok);
    await waitFor(() => expect(sent).toEqual({ reason: 'Wrong quantity' }));
    expect(key).toMatch(/^[0-9a-f-]{36}$/);
  });

  it('offers no reversal without the permission, or for a reversed transaction', async () => {
    signedIn('inventory.stock.view');
    server.use(
      json(
        '/api/v1/transactions/t1/',
        txn({ state: 'REVERSED', reversed_by: 't2', reversed_by_number: 'REV-2026-000001' }),
      ),
    );
    openTxn();
    expect(await screen.findByRole('link', { name: 'REV-2026-000001' }, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Reverse' })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'Audit' })).not.toBeInTheDocument();
  });

  it('says a transaction outside the scope is not found', async () => {
    signedIn('inventory.stock.view');
    server.use(json('/api/v1/transactions/t1/', {}, 404));
    openTxn();
    expect(await screen.findByText('Transaction not found', {}, SLOW)).toBeInTheDocument();
  });
});

describe('unit, ledger, lots and the item tabs', () => {
  it('shows a unit with its history, contents and identifiers', async () => {
    signedIn('inventory.stock.view');
    const unit = {
      ...names,
      id: 'u9',
      oid: 'INV-2026-000001',
      serial_no: 'SN1',
      lot_no: null,
      parent_unit: null,
      parent_oid: null,
      status_code: 'AVAILABLE',
      warehouse_code: 'WH-A',
      location_code: 'A-01',
      in_stock: true,
      last_detected_at: null,
      last_detection_source: '',
      acquired_cost: '99.000000',
    };
    const child = { ...unit, id: 'u10', oid: 'INV-2026-000002' };
    server.use(
      json('/api/v1/units/u9/', unit),
      json('/api/v1/units/u9/history/', page([])),
      json('/api/v1/units/u9/children/', page([child])),
      json('/api/v1/units/u10/children/', page([])),
      json('/api/v1/identifiers/', page([])),
    );
    renderApp(
      <Routes>
        <Route path="/stock/units/:id" element={<UnitPage />} />
      </Routes>,
      '/stock/units/u9',
    );
    expect(await screen.findByText('No movements yet', {}, SLOW)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'Contents' }));
    await userEvent.click(
      await screen.findByRole('button', { name: 'Show what is inside INV-2026-000002' }),
    );
    expect(await screen.findByText('Nothing is packed inside')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'Identifiers' }));
    expect(await screen.findByText('No identifiers')).toBeInTheDocument();
  });

  it('takes the ledger filters from the address', async () => {
    signedIn('inventory.stock.view');
    masters();
    let query = '';
    server.use(
      http.get('*/api/v1/movements/', ({ request }) => {
        query = new URL(request.url).search;
        return HttpResponse.json({ count: null, next: null, previous: null, results: [] });
      }),
    );
    renderApp(<LedgerPage />, '/stock/ledger?lot=lot1');
    expect(await screen.findByText('No movements found', {}, SLOW)).toBeInTheDocument();
    expect(query).toBe('?lot=lot1');
  });

  it('filters lots by expiry date', async () => {
    signedIn('inventory.stock.view');
    const queries: string[] = [];
    server.use(
      http.get('*/api/v1/lots/', ({ request }) => {
        queries.push(new URL(request.url).search);
        return HttpResponse.json(
          page([
            { ...names, id: 'lot1', lot_no: 'L-1', mfg_date: null, expiry_date: '2027-01-31' },
          ]),
        );
      }),
    );
    renderApp(<LotsPage />, '/stock/lots');
    expect(await screen.findByText('31/01/2027', {}, SLOW)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Expiry to'), '2027-03-01');
    await waitFor(() => expect(queries.at(-1)).toContain('expiry_to=2027-03-01'));
  });

  it('fills the item Stock and Ledger tabs', async () => {
    signedIn('inventory.stock.view');
    masters();
    server.use(
      json('/api/v1/stock/', { ...page([stockRow()]), totals }),
      json('/api/v1/movements/', { count: null, next: null, previous: null, results: [] }),
    );
    renderApp(
      <>
        <ItemStockTab itemId="i1" />
        <ItemLedgerTab itemId="i1" />
      </>,
    );
    expect((await screen.findAllByText('1,23,456', {}, SLOW)).length).toBeGreaterThan(0);
    expect(await screen.findByText('No movements found')).toBeInTheDocument();
  });
});

describe('phase 5 audit', () => {
  const asked = (path: string, body: object, seen: URLSearchParams[]) =>
    http.get(`*${path}`, ({ request }) => {
      seen.push(new URL(request.url).searchParams);
      return HttpResponse.json(body);
    });

  it('asks the API for as many rows as each table shows', async () => {
    signedIn('inventory.stock.view');
    masters();
    const stock: URLSearchParams[] = [];
    const card: URLSearchParams[] = [];
    const units: URLSearchParams[] = [];
    server.use(
      asked('/api/v1/stock/', { ...page([stockRow()]), totals }, stock),
      asked(
        '/api/v1/items/i1/bin-card/',
        { ...page([]), opening_balance: '0', closing_balance: '0', uom_code: 'PCS' },
        card,
      ),
      asked('/api/v1/units/', page([]), units),
      json('/api/v1/warehouses/', page([{ id: 'w1', code: 'WH-A', name_en: 'Main', name_bn: '' }])),
      json('/api/v1/movements/', { count: null, next: null, previous: null, results: [] }),
    );
    renderApp(
      <>
        <ItemStockTab itemId="i1" />
        <ItemLedgerTab itemId="i1" />
      </>,
    );
    await waitFor(() => expect(stock.at(-1)?.get('page_size')).toBe('25'), SLOW);
    await userEvent.click(screen.getByRole('combobox'));
    await userEvent.click(await screen.findByTitle(/WH-A/, {}, SLOW));
    await waitFor(() => expect(card.at(-1)?.get('page_size')).toBe('25'), SLOW);
    renderApp(<UnitsDrawer row={stockRow() as unknown as StockRow} onClose={() => undefined} />);
    await waitFor(() => expect(units.at(-1)?.get('page_size')).toBe('25'), SLOW);
  });

  it('pages the unit history by 25 and names the contents in Bangla', async () => {
    signedIn('inventory.stock.view');
    const history: URLSearchParams[] = [];
    const unit = {
      ...names,
      id: 'u9',
      oid: 'INV-2026-000001',
      status_code: 'AVAILABLE',
      last_detected_at: null,
      acquired_cost: null,
    };
    server.use(
      json('/api/v1/units/u9/', unit),
      asked('/api/v1/units/u9/history/', page([]), history),
      json('/api/v1/units/u9/children/', page([{ ...unit, id: 'u10', oid: 'INV-2026-000002' }])),
    );
    await i18n.changeLanguage('bn');
    renderApp(
      <Routes>
        <Route path="/stock/units/:id" element={<UnitPage />} />
      </Routes>,
      '/stock/units/u9',
    );
    await waitFor(() => expect(history.at(-1)?.get('page_size')).toBe('25'), SLOW);
    await userEvent.click(screen.getAllByRole('tab')[1]!);
    const contents = await screen.findByRole('list', {}, SLOW);
    expect(contents).toHaveTextContent('ল্যাপটপ');
  });

  it('translates the reason of a transaction', async () => {
    signedIn('inventory.stock.view');
    server.use(json('/api/v1/transactions/t1/', txn({ reason_code: 'DAMAGE' })));
    openTxn();
    expect(await screen.findByText('Damaged', {}, SLOW)).toBeInTheDocument();
  });

  it('shows which lot the ledger is narrowed to, and lets it be removed', async () => {
    signedIn('inventory.stock.view');
    masters();
    server.use(
      json('/api/v1/lots/lot1/', { ...names, id: 'lot1', lot_no: 'L-77' }),
      json('/api/v1/movements/', { count: null, next: null, previous: null, results: [] }),
    );
    renderApp(<LedgerPage />, '/stock/ledger?lot=lot1');
    const chip = await screen.findByText('Lot: L-77', {}, SLOW);
    await userEvent.click(chip.closest('.ant-tag')!.querySelector('.ant-tag-close-icon')!);
    await waitFor(() => expect(screen.queryByText('Lot: L-77')).not.toBeInTheDocument());
  });
});
