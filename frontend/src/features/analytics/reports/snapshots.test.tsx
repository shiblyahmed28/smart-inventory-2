import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { server } from '@/test/server';
import { renderApp } from '@/test/render';
import { Snapshots } from './Snapshots';

const snapshot = {
  id: 's1',
  period_start: '2026-09-01',
  period_end: '2026-09-30',
  taken_at: '2026-10-01T00:30:00+06:00',
  closing_value: '280.00',
};

describe('monthly snapshots', () => {
  it('lists the months with their value and shows the lines of one', async () => {
    server.use(
      http.get('*/api/v1/snapshots/', () =>
        HttpResponse.json({ results: [snapshot], money: true }),
      ),
      http.get('*/api/v1/snapshots/s1/lines/', () =>
        HttpResponse.json({
          count: 1,
          results: [
            {
              warehouse_code: 'WH-A',
              sku: 'PAP-1',
              item_name_en: 'Paper',
              item_name_bn: 'কাগজ',
              unit_code: 'EA',
              opening_qty: '100',
              in_qty: '50',
              out_qty: '30',
              closing_qty: '120',
              closing_value: '280.00',
            },
          ],
        }),
      ),
    );
    renderApp(<Snapshots />, '/reports/snapshots');
    expect(await screen.findByText('September 2026')).toBeInTheDocument();
    expect(screen.getByText('৳280.00')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'View lines' }));
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByText('Paper', { exact: false })).toBeInTheDocument();
    expect(within(dialog).getByText('120')).toBeInTheDocument();
  });

  it('says so when there is none yet', async () => {
    server.use(
      http.get('*/api/v1/snapshots/', () => HttpResponse.json({ results: [], money: false })),
    );
    renderApp(<Snapshots />, '/reports/snapshots');
    expect(await screen.findByText('No snapshots yet')).toBeInTheDocument();
  });
});
