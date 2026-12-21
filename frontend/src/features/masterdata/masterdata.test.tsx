import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { Route, Routes } from 'react-router';
import { Form } from 'antd';
import { ItemPicker } from '@/components/ItemPicker';
import { PartyPicker } from '@/components/PartyPicker';
import { SupplierPicker } from '@/components/SupplierPicker';
import { applyServerErrors } from '@/components/formHelpers';
import { ApiError } from '@/api/errors';
import { ORG_A, meFixture, page, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { BrandsPage } from './BrandsPage';
import CategoriesPage from './CategoriesPage';
import ItemDetailPage from './ItemDetailPage';
import ItemFormPage from './ItemFormPage';
import ItemsPage from './ItemsPage';
import SetupChecklistPage from './SetupChecklistPage';

const item = {
  id: 'i1',
  sku: 'PAP-00001',
  name_en: 'A4 Offset Paper 80 gsm',
  name_bn: 'এ৪ অফসেট কাগজ',
  description: '',
  category: 'c1',
  item_type: 't1',
  brand: null,
  manufacturer: null,
  base_uom: 'u1',
  purchase_uom: 'u1',
  issue_uom: 'u1',
  tracking_mode: 'BULK',
  is_returnable: false,
  shelf_life_days: null,
  standard_cost: null,
  legacy_code: 'PL 40-112-0087',
  hs_code: '',
  has_movements: true,
  is_active: true,
  custom_fields: { grade: 'A' },
};
const gradeField = {
  id: 'f1',
  entity: 'ITEM',
  item_type: null,
  code: 'grade',
  label_en: 'Grade',
  label_bn: 'গ্রেড',
  data_type: 'TEXT',
  choices: [],
  ref_entity: '',
  is_required: false,
  is_unique: false,
  is_searchable: true,
  sort_order: 1,
  is_active: true,
};
const master = (id: string, code: string, name: string) => ({
  id,
  code,
  name_en: name,
  name_bn: '',
  is_active: true,
});

/** The small lists every item screen reads, plus the item itself. */
function serveCatalogue(over: Partial<typeof item> = {}) {
  server.use(
    http.get('*/api/v1/items/i1/', () => HttpResponse.json({ ...item, ...over })),
    http.get('*/api/v1/categories/c1/', () => HttpResponse.json(master('c1', 'PAP', 'Paper'))),
    http.get('*/api/v1/item-types/t1/', () =>
      HttpResponse.json(master('t1', 'CONS', 'Consumable')),
    ),
    http.get('*/api/v1/uoms/u1/', () => HttpResponse.json(master('u1', 'REAM', 'Ream'))),
    http.get('*/api/v1/item-types/', () =>
      HttpResponse.json(page([master('t1', 'CONS', 'Consumable')])),
    ),
    http.get('*/api/v1/uoms/', () => HttpResponse.json(page([master('u1', 'REAM', 'Ream')]))),
    http.get('*/api/v1/brands/', () => HttpResponse.json(page([]))),
    http.get('*/api/v1/manufacturers/', () => HttpResponse.json(page([]))),
    http.get('*/api/v1/categories/tree/', () =>
      HttpResponse.json([
        { ...master('c1', 'PAP', 'Paper'), parent: null, depth: 0, children: [] },
      ]),
    ),
    http.get('*/api/v1/custom-fields/', () => HttpResponse.json(page([gradeField]))),
    http.get('*/api/v1/uom-conversions/', () => HttpResponse.json(page([]))),
    http.get('*/api/v1/audit-logs/', () => HttpResponse.json({ results: [], next: null })),
    http.get('*/api/v1/attachments/', () => HttpResponse.json(page([]))),
  );
}

// the form waits for the item, then for the custom fields of its type: allow for the chain on a busy machine
const SLOW = { timeout: 5000 };

const editor = (...codes: string[]) =>
  meFixture({ organizations: [ORG_A], permissions: codes.map((c) => perm(c)) });

describe('ItemFormPage', () => {
  const renderEdit = () =>
    renderApp(
      <Routes>
        <Route path="/items/:id/edit" element={<ItemFormPage />} />
        <Route path="/items/:id" element={<div>detail page</div>} />
      </Routes>,
      '/items/i1/edit',
    );

  it('locks tracking mode and base unit after the first movement and says why', async () => {
    serveMe(editor('masterdata.item.view', 'masterdata.item.edit'));
    serveCatalogue();
    renderEdit();
    expect(
      await screen.findByText(/cannot be changed because this item has stock movements/),
    ).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Tracking mode' })).toBeDisabled();
    expect(screen.getByRole('combobox', { name: 'Base unit' })).toBeDisabled();
    expect(screen.getByDisplayValue('PAP-00001')).toBeDisabled();
  });

  it('leaves the fields editable while the item has no movements', async () => {
    serveMe(editor('masterdata.item.view', 'masterdata.item.edit'));
    serveCatalogue({ has_movements: false });
    renderEdit();
    await screen.findByDisplayValue('A4 Offset Paper 80 gsm');
    expect(screen.getByRole('combobox', { name: 'Tracking mode' })).toBeEnabled();
    expect(screen.queryByText(/has stock movements/)).not.toBeInTheDocument();
  });

  it('shows the custom field from the definitions, saves its value and goes to the item', async () => {
    serveMe(editor('masterdata.item.view', 'masterdata.item.edit'));
    serveCatalogue();
    const bodies: Record<string, unknown>[] = [];
    server.use(
      http.patch('*/api/v1/items/i1/', async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json(item);
      }),
    );
    const u = userEvent.setup();
    renderEdit();
    // the label is tied to the input (screen readers, and Playwright's getByLabel)
    const grade = await screen.findByLabelText('Grade', {}, SLOW);
    expect(grade).toHaveValue('A');
    await u.clear(grade);
    await u.type(grade, 'B');
    await u.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({ custom_fields: { grade: 'B' }, name_en: item.name_en });
    expect(await screen.findByText('detail page')).toBeInTheDocument();
  });

  it('puts a server error for a custom field under that field', async () => {
    serveMe(editor('masterdata.item.view', 'masterdata.item.edit'));
    serveCatalogue();
    server.use(
      http.patch('*/api/v1/items/i1/', () =>
        HttpResponse.json(
          {
            error: {
              code: 'validation_error',
              message: 'Invalid',
              details: [
                { field: 'custom_fields.grade', code: 'invalid', message: 'Grade is not valid.' },
              ],
            },
          },
          { status: 400 },
        ),
      ),
    );
    const u = userEvent.setup();
    renderEdit();
    await screen.findByDisplayValue('A', {}, SLOW);
    await u.click(screen.getByRole('button', { name: 'Save' }));
    const message = await screen.findByText('Grade is not valid.');
    // under the Grade field, not in a general alert
    expect(message.closest('.ant-form-item')).toHaveTextContent('Grade');
  });
});

describe('applyServerErrors', () => {
  it('maps custom_fields.<code> to the nested form field', () => {
    let seen: unknown;
    function Probe() {
      const [form] = Form.useForm();
      return (
        <Form form={form}>
          <Form.Item name={['custom_fields', 'ram']}>
            <input aria-label="ram" />
          </Form.Item>
          <button
            type="button"
            onClick={() => {
              seen = applyServerErrors(
                form,
                new ApiError(
                  400,
                  'x',
                  'm',
                  'm',
                  'm',
                  [{ field: 'custom_fields.ram', code: 'c', message: 'Too big' }],
                  '',
                ),
              );
            }}
          >
            go
          </button>
        </Form>
      );
    }
    renderApp(<Probe />);
    screen.getByRole('button', { name: 'go' }).click();
    return waitFor(() => {
      expect(screen.getByText('Too big')).toBeInTheDocument();
      expect(seen).toBeNull(); // nothing left over for a general alert
    });
  });
});

describe('ItemDetailPage', () => {
  it('shows the header badges, the tabs and the locked-unit hint', async () => {
    serveMe(editor('masterdata.item.view', 'masterdata.item.edit', 'inventory.stock.view'));
    serveCatalogue();
    renderApp(
      <Routes>
        <Route path="/items/:id" element={<ItemDetailPage />} />
      </Routes>,
      '/items/i1',
    );
    expect(await screen.findByText('PAP-00001')).toBeInTheDocument();
    expect(screen.getAllByText('PL 40-112-0087').length).toBeGreaterThan(0);
    for (const name of [
      'General',
      'Units',
      'Custom fields',
      'Attachments',
      'Audit',
      'Stock',
      'Ledger',
    ])
      expect(screen.getByRole('tab', { name })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Edit' })).toBeInTheDocument();
    expect(
      await screen.findByText(/cannot be changed because this item has stock movements/),
    ).toBeInTheDocument();
    const u = userEvent.setup();
    await u.click(screen.getByRole('tab', { name: 'Custom fields' }));
    expect(await screen.findByText('Grade')).toBeInTheDocument();
    expect(screen.getByText('A')).toBeInTheDocument();
    await u.click(screen.getByRole('tab', { name: 'Units' }));
    expect(await screen.findByText(/locked after first movement/)).toBeInTheDocument();
  });

  it('hides Edit and Deactivate without the edit permission (the API refuses anyway)', async () => {
    serveMe(editor('masterdata.item.view'));
    serveCatalogue();
    renderApp(
      <Routes>
        <Route path="/items/:id" element={<ItemDetailPage />} />
      </Routes>,
      '/items/i1',
    );
    await screen.findByText('PAP-00001');
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Deactivate' })).not.toBeInTheDocument();
  });

  it('shows an error state with retry when the item cannot load', async () => {
    serveMe(editor('masterdata.item.view'));
    server.use(
      http.get('*/api/v1/items/i1/', () =>
        HttpResponse.json({ error: { code: 'not_found', message: 'x' } }, { status: 404 }),
      ),
    );
    renderApp(
      <Routes>
        <Route path="/items/:id" element={<ItemDetailPage />} />
      </Routes>,
      '/items/i1',
    );
    expect(await screen.findByText('Could not load the item')).toBeInTheDocument();
  });
});

describe('ItemsPage', () => {
  it('lists items and sends the search term to the server', async () => {
    serveMe(editor('masterdata.item.view', 'masterdata.item.create'));
    serveCatalogue();
    const searches: (string | null)[] = [];
    server.use(
      http.get('*/api/v1/items/', ({ request }) => {
        searches.push(new URL(request.url).searchParams.get('search'));
        return HttpResponse.json(page([item]));
      }),
    );
    const u = userEvent.setup();
    renderApp(<ItemsPage />);
    expect(await screen.findByRole('link', { name: 'PAP-00001' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'New item' })).toBeInTheDocument();
    await u.type(screen.getByRole('searchbox', { name: /Search SKU/ }), 'কাগজ{Enter}');
    await waitFor(() => expect(searches).toContain('কাগজ'));
  });

  it('has no New item button without the create permission, and shows the empty state', async () => {
    serveMe(editor('masterdata.item.view'));
    server.use(http.get('*/api/v1/items/', () => HttpResponse.json(page([]))));
    renderApp(<ItemsPage />);
    expect(await screen.findByText('No items found')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New item' })).not.toBeInTheDocument();
  });

  it('shows an error state when the list cannot load', async () => {
    serveMe(editor('masterdata.item.view'));
    server.use(
      http.get('*/api/v1/items/', () =>
        HttpResponse.json({ error: { code: 'server_error', message: 'x' } }, { status: 500 }),
      ),
    );
    renderApp(<ItemsPage />);
    expect(await screen.findByText('Could not load the list')).toBeInTheDocument();
  });
});

describe('ItemPicker', () => {
  it('searches as you type and shows SKU and name of the chosen item', async () => {
    serveMe(editor('masterdata.item.view'));
    const terms: (string | null)[] = [];
    server.use(
      http.get('*/api/v1/items/i1/', () => HttpResponse.json(item)),
      http.get('*/api/v1/items/', ({ request }) => {
        terms.push(new URL(request.url).searchParams.get('search'));
        return HttpResponse.json(page([item]));
      }),
    );
    const u = userEvent.setup();
    renderApp(<ItemPicker />);
    await u.click(screen.getByRole('combobox'));
    await u.type(screen.getByRole('combobox'), 'offset');
    await waitFor(() => expect(terms).toContain('offset'));
    const option = await screen.findByText('PAP-00001');
    await u.click(option);
    await waitFor(() =>
      expect(document.querySelector('.ant-select')).toHaveTextContent('A4 Offset Paper 80 gsm'),
    );
  });
});

describe('BrandsPage (the shared master list)', () => {
  it('creates a brand and never sends the code when changing one', async () => {
    serveMe(editor('masterdata.item.view', 'masterdata.category.manage'));
    const brand = { ...master('b1', 'ACME', 'Acme'), country: 'BD' };
    const posts: Record<string, unknown>[] = [];
    const patches: Record<string, unknown>[] = [];
    server.use(
      http.get('*/api/v1/brands/', () => HttpResponse.json(page([brand]))),
      http.post('*/api/v1/brands/', async ({ request }) => {
        posts.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json(brand, { status: 201 });
      }),
      http.patch('*/api/v1/brands/b1/', async ({ request }) => {
        patches.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json(brand);
      }),
    );
    const u = userEvent.setup();
    renderApp(<BrandsPage />);
    await screen.findByText('Acme');
    await u.click(screen.getByRole('button', { name: 'New brand' }));
    let dialog = await screen.findByRole('dialog');
    await u.type(within(dialog).getByLabelText('Code'), 'NOVA');
    await u.type(within(dialog).getByLabelText('Name (English)'), 'Nova');
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatchObject({ code: 'NOVA', name_en: 'Nova' });

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    await u.click(screen.getByRole('button', { name: 'Edit' }));
    dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByLabelText('Code')).toBeDisabled();
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(patches).toHaveLength(1));
    expect(patches[0]).not.toHaveProperty('code');
  });

  it('is read-only without the manage permission', async () => {
    serveMe(editor('masterdata.item.view'));
    server.use(
      http.get('*/api/v1/brands/', () => HttpResponse.json(page([master('b1', 'ACME', 'Acme')]))),
    );
    renderApp(<BrandsPage />);
    await screen.findByText('Acme');
    expect(screen.queryByRole('button', { name: 'New brand' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
  });
});

describe('CategoriesPage', () => {
  const tree = [
    {
      ...master('c1', 'PAP', 'Paper'),
      parent: null,
      depth: 0,
      children: [{ ...master('c2', 'A4', 'A4 sheets'), parent: 'c1', depth: 1, children: [] }],
    },
  ];

  it('shows the tree and moves a category from the dialog (keyboard and phone way)', async () => {
    serveMe(editor('masterdata.item.view', 'masterdata.category.manage'));
    const moves: Record<string, unknown>[] = [];
    server.use(
      http.get('*/api/v1/categories/tree/', () => HttpResponse.json(tree)),
      http.get('*/api/v1/categories/:id/', ({ params }) =>
        HttpResponse.json({ ...master(String(params.id), 'X', 'X'), sku_prefix: 'PAP' }),
      ),
      http.post('*/api/v1/categories/c2/move/', async ({ request }) => {
        moves.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json({});
      }),
    );
    const u = userEvent.setup();
    renderApp(<CategoriesPage />);
    await u.click(await screen.findByText(/A4 sheets/));
    await u.click(await screen.findByRole('button', { name: 'Move' }));
    const dialog = await screen.findByRole('dialog');
    // clear the parent: it becomes a top-level category
    await u.hover(within(dialog).getByRole('combobox'));
    const clear = dialog.querySelector('.ant-select-clear');
    expect(clear).not.toBeNull();
    await u.click(clear as Element);
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(moves).toEqual([{ parent: null }]));
  });

  it('has no Move or New buttons for a read-only member, and shows an empty state', async () => {
    serveMe(editor('masterdata.item.view'));
    server.use(http.get('*/api/v1/categories/tree/', () => HttpResponse.json([])));
    renderApp(<CategoriesPage />);
    expect(await screen.findByText('No categories yet')).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /New top-level category/ }),
    ).not.toBeInTheDocument();
  });
});

describe('SetupChecklistPage', () => {
  it('marks each step done or to do from the data, and says which it may not see', async () => {
    serveMe(editor('masterdata.item.view', 'rbac.role.view'));
    const counts: Record<string, number> = {
      'fiscal-years': 1,
      uoms: 5,
      categories: 0,
      'item-types': 2,
      items: 0,
      roles: 3,
      'role-assignments': 2,
    };
    server.use(
      http.get('*/api/v1/organizations/org-a/', () =>
        HttpResponse.json({ id: 'org-a', legal_name: 'Alpha Limited' }),
      ),
      http.get('*/api/v1/email-config/', () =>
        HttpResponse.json({ configured: false, has_password: false }),
      ),
      ...Object.entries(counts).map(([resource, n]) =>
        http.get(`*/api/v1/${resource}/`, () =>
          HttpResponse.json({ count: n, next: null, previous: null, results: [] }),
        ),
      ),
    );
    renderApp(<SetupChecklistPage />);
    const row = (id: string) => within(screen.getByTestId(`setup-${id}`));
    await waitFor(
      () =>
        expect(
          [...document.querySelectorAll('[data-testid^=setup-]')]
            .filter((li) => li.textContent?.includes('Checking…'))
            .map((li) => li.getAttribute('data-testid')),
        ).toEqual([]),
      SLOW,
    );
    expect(row('uoms').getByText('Done')).toBeInTheDocument();
    expect(row('items').getByText('To do')).toBeInTheDocument();
    expect(row('categories').getByText('To do')).toBeInTheDocument();
    expect(row('organization').getByText('Done')).toBeInTheDocument();
    expect(row('email').getByText('To do')).toBeInTheDocument();
    expect(row('openingStock').getByText('No access')).toBeInTheDocument();
    // the checklist links only to screens the person may open
    expect((await row('items')).getByRole('link', { name: 'Open' })).toHaveAttribute(
      'href',
      '/items',
    );
    expect((await row('email')).queryByRole('link', { name: 'Open' })).not.toBeInTheDocument();
  });
});

describe('SetupChecklistPage roles step', () => {
  it('is only done when roles exist and someone holds one', async () => {
    serveMe(editor('masterdata.item.view', 'rbac.role.view'));
    const counts: Record<string, number> = {
      'fiscal-years': 1,
      uoms: 1,
      categories: 1,
      'item-types': 1,
      items: 1,
      roles: 3,
      'role-assignments': 0,
    };
    server.use(
      http.get('*/api/v1/organizations/org-a/', () =>
        HttpResponse.json({ id: 'org-a', legal_name: 'Alpha Limited' }),
      ),
      http.get('*/api/v1/email-config/', () =>
        HttpResponse.json({ configured: true, has_password: true }),
      ),
      ...Object.entries(counts).map(([resource, n]) =>
        http.get(`*/api/v1/${resource}/`, () =>
          HttpResponse.json({ count: n, next: null, previous: null, results: [] }),
        ),
      ),
    );
    renderApp(<SetupChecklistPage />);
    await waitFor(
      () =>
        expect(within(screen.getByTestId('setup-roles')).getByText('To do')).toBeInTheDocument(),
      SLOW,
    );
  });
});

describe('SetupChecklistPage warehouse steps', () => {
  const serveCounts = (counts: Record<string, number>) =>
    server.use(
      http.get('*/api/v1/organizations/org-a/', () =>
        HttpResponse.json({ id: 'org-a', legal_name: 'Alpha Limited' }),
      ),
      http.get('*/api/v1/email-config/', () =>
        HttpResponse.json({ configured: true, has_password: true }),
      ),
      ...Object.entries(counts).map(([resource, n]) =>
        http.get(`*/api/v1/${resource}/`, () =>
          HttpResponse.json({ count: n, next: null, previous: null, results: [] }),
        ),
      ),
    );
  const base = {
    'fiscal-years': 1,
    uoms: 1,
    categories: 1,
    'item-types': 1,
    items: 1,
    roles: 1,
    'role-assignments': 1,
  };

  it('counts warehouses and locations: a warehouse without locations is done / to do', async () => {
    serveMe(editor('masterdata.item.view', 'warehouses.warehouse.view'));
    serveCounts({ ...base, warehouses: 2, locations: 0 });
    renderApp(<SetupChecklistPage />);
    const row = (id: string) => within(screen.getByTestId(`setup-${id}`));
    await waitFor(() => expect(row('warehouses').getByText('Done')).toBeInTheDocument(), SLOW);
    await waitFor(() => expect(row('locations').getByText('To do')).toBeInTheDocument(), SLOW);
    expect(row('warehouses').getByText(/2/)).toBeInTheDocument();
    expect((await row('warehouses')).getByRole('link', { name: 'Open' })).toHaveAttribute(
      'href',
      '/warehouses',
    );
  });

  it('says "No access" for both steps, with no link and no request, without the view permission', async () => {
    serveMe(editor('masterdata.item.view'));
    const asked: string[] = [];
    serveCounts({ ...base, warehouses: 5, locations: 5 });
    server.use(
      http.get('*/api/v1/warehouses/', () => {
        asked.push('warehouses');
        return HttpResponse.json(page([]));
      }),
      http.get('*/api/v1/locations/', () => {
        asked.push('locations');
        return HttpResponse.json(page([]));
      }),
    );
    renderApp(<SetupChecklistPage />);
    const row = (id: string) => within(screen.getByTestId(`setup-${id}`));
    await waitFor(() => expect(row('warehouses').getByText('No access')).toBeInTheDocument(), SLOW);
    expect(row('locations').getByText('No access')).toBeInTheDocument();
    expect(row('warehouses').queryByRole('link', { name: 'Open' })).not.toBeInTheDocument();
    expect(asked).toEqual([]);
  });
});

describe('SupplierPicker and PartyPicker', () => {
  it('search suppliers as you type and show the chosen one by name', async () => {
    serveMe(editor('masterdata.supplier.view'));
    const terms: (string | null)[] = [];
    const supplier = { ...master('s1', 'SUP-1', 'Padma Paper Mills'), name_bn: 'পদ্মা পেপার মিলস' };
    server.use(
      http.get('*/api/v1/suppliers/s1/', () => HttpResponse.json(supplier)),
      http.get('*/api/v1/suppliers/', ({ request }) => {
        terms.push(new URL(request.url).searchParams.get('search'));
        return HttpResponse.json(page([supplier]));
      }),
    );
    const u = userEvent.setup();
    renderApp(<SupplierPicker />);
    await u.click(screen.getByRole('combobox'));
    await u.type(screen.getByRole('combobox'), 'padma');
    await waitFor(() => expect(terms).toContain('padma'));
    await u.click(await screen.findByText(/Padma Paper Mills/, {}, SLOW));
    await waitFor(() =>
      expect(document.querySelector('.ant-select')).toHaveTextContent('Padma Paper Mills'),
    );
  });

  it('search receivers across types and show the type beside the name', async () => {
    serveMe(editor('masterdata.item.view'));
    const terms: (string | null)[] = [];
    const party = {
      id: 'p1',
      party_type: 'CUSTOMER',
      name_en: 'Port Site Office',
      name_bn: '',
      is_active: true,
    };
    server.use(
      http.get('*/api/v1/parties/p1/', () => HttpResponse.json(party)),
      http.get('*/api/v1/parties/', ({ request }) => {
        terms.push(new URL(request.url).searchParams.get('search'));
        return HttpResponse.json(page([party]));
      }),
    );
    const u = userEvent.setup();
    renderApp(<PartyPicker />);
    await u.click(screen.getByRole('combobox'));
    await u.type(screen.getByRole('combobox'), 'port');
    await waitFor(() => expect(terms).toContain('port'));
    const option = await screen.findByText(/Port Site Office/, {}, SLOW);
    expect(option.parentElement).toHaveTextContent('Customer');
    await u.click(option);
    await waitFor(() =>
      expect(document.querySelector('.ant-select')).toHaveTextContent('Port Site Office'),
    );
  });
});
