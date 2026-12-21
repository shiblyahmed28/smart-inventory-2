import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import EntitlementsPage from './EntitlementsPage';

const SLOW = { timeout: 8000 };
const get = (path: string, body: object, status = 200) =>
  http.get(`*/api/v1/${path}`, () => HttpResponse.json(body, { status }));

const rule = {
  id: 'r1',
  who_type: 'DESIGNATION',
  role: null,
  role_name: null,
  designation: 'Officer',
  org_unit: null,
  org_unit_name: null,
  employee: null,
  employee_name: null,
  item: 'i1',
  item_code: 'STA-00001',
  item_name: 'Ball Pen Blue',
  category: null,
  category_name: null,
  qty: '5.000000',
  period: 'MONTH',
  mode: 'BLOCK',
  extra_role: null,
  is_active: true,
};

const choices = () => [
  get('roles/', page([])),
  get('users/', page([])),
  get('employees/', page([])),
  get('categories/tree/', []),
  get('org-units/tree/', []),
  get('items/i1/', { id: 'i1', sku: 'STA-00001', name_en: 'Ball Pen Blue', name_bn: '' }),
  get('items/', page([])),
];

beforeEach(() => serveMe(meFixture({ permissions: [perm('workflow.entitlement.manage')] })));

describe('EntitlementsPage', () => {
  it('lists the rules and switches one off', async () => {
    let removed = false;
    server.use(
      get('entitlements/', page([rule])),
      ...choices(),
      http.delete('*/api/v1/entitlements/r1/', () => {
        removed = true;
        return HttpResponse.json({ ...rule, is_active: false });
      }),
    );
    renderApp(<EntitlementsPage />);
    expect(await screen.findByText(/Officer/, {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText('STA-00001 · Ball Pen Blue')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('switch'));
    await waitFor(() => expect(removed).toBe(true));
  });

  it('saves a changed quantity', async () => {
    let sent: Record<string, unknown> | undefined;
    server.use(
      get('entitlements/', page([rule])),
      ...choices(),
      http.patch('*/api/v1/entitlements/r1/', async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(rule);
      }),
    );
    renderApp(<EntitlementsPage />);
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }, SLOW));
    const qty = await screen.findByRole('textbox', { name: 'Quantity in the period' }, SLOW);
    await userEvent.clear(qty);
    await userEvent.type(qty, '8');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(sent).toMatchObject({ qty: '8', item: 'i1', category: null }));
  });
});
