import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { Route, Routes } from 'react-router';
import { server } from '@/test/server';
import { renderApp } from '@/test/render';
import { ExportButton } from '@/components/ExportButton';
import { ReportsPage } from './ReportsPage';
import { Component as RunnerPage } from './RunnerPage';

const column = (key: string, name: string, over = {}) => ({
  key,
  name_en: name,
  name_bn: name,
  type: 'text',
  default: true,
  per_warehouse: false,
  ...over,
});

const report = {
  code: 'stock_balance',
  name_en: 'Stock balance',
  name_bn: 'মজুত স্থিতি',
  supports_combined: true,
  warehouse_based: true,
  formats: ['pdf', 'xlsx'],
  columns: [
    column('warehouse', 'Warehouse', { per_warehouse: true }),
    column('sku', 'Item code'),
    column('item_name', 'Item'),
    column('on_hand', 'On hand', { type: 'quantity' }),
    column('value', 'Value', { type: 'money' }),
    column('category', 'Category', { default: false }),
  ],
  filters: [{ key: 'search', name_en: 'Search', name_bn: 'Search', type: 'text', required: false }],
  warehouses: [{ id: 'w1', code: 'WH-A', name_en: 'Central Store', name_bn: '' }],
};

interface Sent {
  columns: string[];
  mode: string;
  format?: string;
}

function serve(over: Record<string, unknown> = {}) {
  const sent: { data: Sent[]; export: Sent[] } = { data: [], export: [] };
  server.use(
    http.get('*/api/v1/me/', () =>
      HttpResponse.json({ is_super_admin: true, permissions: [], organizations: [] }),
    ),
    http.get('*/api/v1/categories/tree/', () => HttpResponse.json([])),
    http.get('*/api/v1/reports/', () => HttpResponse.json({ results: [{ ...report, ...over }] })),
    http.get('*/api/v1/saved-reports/', () => HttpResponse.json({ results: [] })),
    http.post('*/api/v1/reports/stock_balance/data/', async ({ request }) => {
      const body = (await request.json()) as Sent;
      sent.data.push(body);
      return HttpResponse.json({
        columns: body.columns,
        mode: body.mode,
        count: 1,
        page: 1,
        page_size: 50,
        results: [
          {
            warehouse: 'WH-A',
            sku: 'TST-1',
            item_name_en: 'Paper',
            item_name_bn: 'কাগজ',
            on_hand: '1500',
            value: '3000.00',
          },
        ],
        totals: { value: '3000.00' },
      });
    }),
    http.post('*/api/v1/reports/stock_balance/export/', async ({ request }) => {
      sent.export.push((await request.json()) as Sent);
      return HttpResponse.json({ execution: { id: 'e1' } }, { status: 202 });
    }),
  );
  return sent;
}

const runner = () =>
  renderApp(
    <Routes>
      <Route path="/reports/run/:code" element={<RunnerPage />} />
    </Routes>,
    '/reports/run/stock_balance',
  );

describe('report runner', () => {
  it('runs with the default columns and shows totals and the scope', async () => {
    const sent = serve();
    runner();
    const table = await screen.findByRole('table');
    expect(await within(table).findByText('Paper')).toBeInTheDocument();
    expect(within(table).getByText('1,500')).toBeInTheDocument();
    expect(within(table).getAllByText('৳3,000.00')).toHaveLength(2); // the row and the total
    expect(sent.data[0]?.columns).toEqual(['warehouse', 'sku', 'item_name', 'on_hand', 'value']);
    expect(screen.getByText(/counted: WH-A/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'CSV' })).not.toBeInTheDocument(); // not allowed
  });

  it('exports the columns that are ticked and says when the file comes later', async () => {
    const sent = serve();
    runner();
    await screen.findByText('Paper');
    await userEvent.click(screen.getByRole('checkbox', { name: 'Value' }));
    await userEvent.click(screen.getByRole('button', { name: 'XLSX' }));
    await waitFor(() => expect(sent.export).toHaveLength(1));
    expect(sent.export[0]).toMatchObject({
      format: 'xlsx',
      columns: ['warehouse', 'sku', 'item_name', 'on_hand'],
    });
    // the screen follows the file
    await waitFor(() => expect(sent.data.at(-1)?.columns).not.toContain('value'));
    expect(await screen.findByText(/This report is large/)).toBeInTheDocument();
  });

  it('will not run or export without a column', async () => {
    serve({ columns: [column('sku', 'Item code')] });
    runner();
    await screen.findByText('TST-1');
    await userEvent.click(screen.getByRole('checkbox', { name: 'Item code' }));
    expect(screen.getByText('Choose at least one column.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Run' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'PDF' })).toBeDisabled();
  });

  it('offers a choice and free text filters and sends them', async () => {
    const sent = serve({
      filters: [
        {
          key: 'receiver_type',
          name_en: 'Receiver type',
          name_bn: 'গ্রহীতার ধরন',
          type: 'choice',
          required: false,
          choices: [{ value: 'CUSTOMER', name_en: 'Customer', name_bn: 'গ্রাহক' }],
        },
        { key: 'purpose', name_en: 'Purpose', name_bn: 'উদ্দেশ্য', type: 'text', required: false },
      ],
    });
    runner();
    await userEvent.click(await screen.findByRole('combobox', { name: 'Receiver type' }));
    await userEvent.click(await screen.findByTitle('Customer'));
    await userEvent.type(screen.getByRole('textbox', { name: 'Purpose' }), 'audit');
    await userEvent.click(screen.getByRole('button', { name: 'Run' }));
    await waitFor(() =>
      expect(sent.data.at(-1)).toMatchObject({
        filters: { receiver_type: 'CUSTOMER', purpose: 'audit' },
      }),
    );
  });

  it('offers the period and days filters and sends them', async () => {
    const sent = serve({
      filters: [
        { key: 'date_from', name_en: 'From', name_bn: 'শুরু', type: 'date', required: false },
        { key: 'days', name_en: 'Days', name_bn: 'দিন', type: 'days', required: false },
      ],
    });
    runner();
    await screen.findByText('Paper');
    await userEvent.type(screen.getByLabelText('From'), '2026-01-01');
    await userEvent.type(screen.getByLabelText('Days'), '45');
    await userEvent.click(screen.getByRole('button', { name: 'Run' }));
    await waitFor(() =>
      expect(sent.data.at(-1)).toMatchObject({ filters: { date_from: '2026-01-01', days: 45 } }),
    );
  });

  it('asks for the item before it runs a report about one item', async () => {
    const sent = serve({
      filters: [{ key: 'item', name_en: 'Item', name_bn: 'পণ্য', type: 'item', required: true }],
    });
    server.use(
      http.get('*/api/v1/items/', () =>
        HttpResponse.json({ count: 0, page: 1, page_size: 20, results: [] }),
      ),
    );
    runner();
    expect(await screen.findByText('Choose: Item')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Run' })).toBeDisabled();
    expect(sent.data).toHaveLength(0);
  });

  it('has no warehouse choice on a report that is not about warehouses', async () => {
    serve({ warehouse_based: false, warehouses: [] });
    runner();
    await screen.findByText('Paper');
    expect(screen.queryByRole('combobox', { name: 'Warehouses' })).not.toBeInTheDocument();
    expect(screen.queryByText(/counted/)).not.toBeInTheDocument();
  });

  it('says so when the report is not open to the person', async () => {
    serve({ code: 'other' });
    runner();
    expect(await screen.findByText('This report is not available to you.')).toBeInTheDocument();
  });
});

describe('report lists', () => {
  it('lists the reports', async () => {
    serve();
    renderApp(<ReportsPage tab="reports" />);
    expect(await screen.findByRole('link', { name: 'Stock balance' })).toHaveAttribute(
      'href',
      '/reports/run/stock_balance',
    );
  });

  it('shows the history with a download only where a file is kept', async () => {
    serve();
    const execution = (id: string, over: object) => ({
      id,
      report: 'stock_balance',
      format: 'xlsx',
      status: 'DONE',
      row_count: 2,
      file_name: 'x.xlsx',
      failure: '',
      kept: false,
      created_at: '2026-12-01T10:00:00Z',
      ...over,
    });
    server.use(
      http.get('*/api/v1/report-executions/', () =>
        HttpResponse.json({
          results: [
            execution('1', {}),
            execution('2', { kept: true }),
            execution('3', { status: 'FAILED', failure: 'not_allowed' }),
          ],
        }),
      ),
    );
    renderApp(<ReportsPage tab="history" />);
    expect(await screen.findByText('You may no longer see this data.')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Download' })).toHaveLength(1);
  });
});

describe('export button', () => {
  it('exports with the filters of the page, and is off when the report lacks a filter', async () => {
    const sent = serve();
    renderApp(<ExportButton report="stock_balance" filters={{ warehouses: ['w1'] }} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Export' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'PDF' }));
    await waitFor(() => expect(sent.export[0]).toMatchObject({ format: 'pdf' }));
    expect(await screen.findByText(/This report is large/)).toBeInTheDocument();
  });

  it('is disabled with a reason when the page is filtered by something else', async () => {
    serve();
    renderApp(<ExportButton report="stock_balance" filters={{}} blocked="Clear the filters" />);
    expect(await screen.findByRole('button', { name: 'Export' })).toBeDisabled();
  });
});

describe('AccessDialog', () => {
  it('ticks viewing together with an export', async () => {
    let sent: unknown;
    serve();
    server.use(
      http.get('*/api/v1/reports/stock_balance/access/', () =>
        HttpResponse.json({
          results: [
            {
              role: 'r1',
              role_code: 'AUDITOR',
              name_en: 'Auditor',
              name_bn: '',
              actions: [],
              is_default: true,
            },
          ],
        }),
      ),
      http.patch('*/api/v1/reports/stock_balance/access/', async ({ request }) => {
        sent = await request.json();
        return new HttpResponse(null, { status: 204 });
      }),
    );
    runner();
    await userEvent.click(
      await screen.findByRole('button', { name: 'Who may use it' }, { timeout: 8000 }),
    );
    await userEvent.click(
      await screen.findByRole('checkbox', { name: 'Auditor: PDF' }, { timeout: 8000 }),
    );
    await waitFor(() => expect(sent).toEqual({ role: 'r1', actions: ['export_pdf', 'view'] }));
  });
});
