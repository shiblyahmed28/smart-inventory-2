import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { server } from '@/test/server';
import { renderApp } from '@/test/render';
import { Component as DashboardPage, daysAgo } from './DashboardPage';

vi.mock('./EChart', () => ({
  default: ({ label }: { label: string }) => <div>chart:{label}</div>,
}));

const widget = (code: string, title: string, params = ['warehouse']) => ({
  code,
  title_en: title,
  title_bn: title,
  kind: 'kpi',
  params,
});

const card = (code: string, x: number, hidden = false) => ({ code, x, y: 0, w: 4, h: 2, hidden });

const board = {
  code: 'operational',
  title_en: 'Operations',
  title_bn: 'Operations',
  widgets: [
    widget('items_in_stock', 'Items in stock'),
    widget('stock_value', 'Stock value'),
    widget('receipts_issues_trend', 'Receipts and issues', ['date_from', 'warehouse']),
    widget('low_stock', 'Items to reorder'),
  ],
  layout: [
    card('items_in_stock', 0),
    card('stock_value', 4),
    card('receipts_issues_trend', 8),
    card('low_stock', 0, true),
  ],
  layout_source: 'default',
  filters: {},
  warehouses: [{ id: 'w1', code: 'WH-A', name_en: 'Central Store', name_bn: '' }],
};

const answers: Record<string, unknown> = {
  items_in_stock: { value: 12 },
  stock_value: { value: null },
  receipts_issues_trend: {
    bucket: 'day',
    points: [{ date: '2026-12-01', receipts: 2, issues: 1 }],
  },
};

function serve(boards: unknown) {
  server.use(
    http.get('*/api/v1/me/', () =>
      HttpResponse.json({ is_super_admin: false, permissions: [], organizations: [] }),
    ),
    http.get('*/api/v1/dashboards/', () => HttpResponse.json({ results: boards })),
    http.get('*/api/v1/dashboard-widgets/:code/data/', ({ params }) =>
      HttpResponse.json({ code: params.code, kind: 'kpi', data: answers[String(params.code)] }),
    ),
  );
}

describe('dashboard', () => {
  it('shows the cards of the layout with their numbers, hidden money and charts', async () => {
    serve([board]);
    renderApp(<DashboardPage />);
    expect(await screen.findByText('12')).toBeInTheDocument();
    expect(screen.getByText('Values are not shown to you.')).toBeInTheDocument();
    expect(await screen.findByText('chart:Receipts and issues')).toBeInTheDocument();
    expect(screen.getByText(/WH-A Central Store/)).toBeInTheDocument();
    expect(screen.queryByText('Items to reorder')).not.toBeInTheDocument();
  });

  it('brings a hidden card back and saves the layout', async () => {
    serve([board]);
    let sent: { layout: { code: string; hidden: boolean }[] } | undefined;
    server.use(
      http.patch('*/api/v1/dashboards/operational/layout/', async ({ request }) => {
        sent = (await request.json()) as typeof sent;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    answers.low_stock = { rows: [] };
    const user = userEvent.setup();
    renderApp(<DashboardPage />);
    await user.click(await screen.findByRole('button', { name: 'Edit layout' }));
    await user.click(screen.getByRole('button', { name: 'Show Items to reorder' }));
    await user.click(screen.getByRole('button', { name: 'Save layout' }));
    await waitFor(() => expect(sent).toBeDefined());
    expect(sent?.layout.find((x) => x.code === 'low_stock')?.hidden).toBe(false);
  });

  it('says so when no dashboard is open to the person', async () => {
    server.use(
      http.get('*/api/v1/dashboards/', () =>
        HttpResponse.json({ error: { code: 'permission_denied', message: 'x' } }, { status: 403 }),
      ),
    );
    renderApp(<DashboardPage />);
    expect(await screen.findByText('No dashboard is open to you.')).toBeInTheDocument();
  });

  it('counts the period back from today, today included', () => {
    expect(daysAgo(7, new Date(2026, 0, 3))).toBe('2025-12-28');
  });
});
