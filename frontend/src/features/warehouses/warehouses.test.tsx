import { createEvent, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { Route, Routes } from 'react-router';
import { useTypeRules } from '@/api/warehouses';
import { ScopeChip } from '@/features/rbac/ScopeChip';
import { AssignModal } from '@/features/rbac/AssignModal';
import i18n from '@/i18n';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { BulkLocationsDialog } from './BulkLocationsDialog';
import LevelsPage from './LevelsPage';
import WarehouseDetailPage from './WarehouseDetailPage';
import WarehousesPage from './WarehousesPage';

const SLOW = { timeout: 5000 };

const wh = (over = {}) => ({
  id: 'w1',
  code: 'WH-A',
  name_en: 'Central Store',
  name_bn: 'কেন্দ্রীয় ভান্ডার',
  warehouse_type: 'CENTRAL',
  status: 'ACTIVE',
  is_active: true,
  org_unit: 'ou1',
  org_unit_code: 'HO',
  address: 'Motijheel, Dhaka',
  latitude: null,
  longitude: null,
  location_count: 30,
  custom_fields: {},
  ...over,
});
const loc = (over = {}) => ({
  id: 'l1',
  warehouse: 'w1',
  parent: null,
  code: 'A',
  full_code: 'A',
  name_en: 'General stores',
  name_bn: '',
  depth: 1,
  level_name_en: 'Zone',
  level_name_bn: 'জোন',
  status: 'ACTIVE',
  is_active: true,
  system_type: '',
  is_virtual: false,
  is_pickable: true,
  is_receivable: true,
  capacity_qty: null,
  capacity_uom: null,
  capacity_uom_code: null,
  capacity_weight: null,
  capacity_volume: null,
  children: [],
  ...over,
});
const levels = [
  { id: null, warehouse: null, depth: 1, name_en: 'Zone', name_bn: 'জোন', in_use: true },
  { id: null, warehouse: null, depth: 2, name_en: 'Aisle', name_bn: 'আইল', in_use: false },
];

const fireField = {
  id: 'cf1',
  entity: 'WAREHOUSE',
  code: 'fire_cert',
  label_en: 'Fire certificate',
  label_bn: 'ফায়ার সার্টিফিকেট',
  data_type: 'TEXT',
  choices: [],
  ref_entity: '',
  item_type: null,
  is_required: false,
  is_unique: false,
  is_active: true,
  sort_order: 1,
};
/** The organization's warehouse custom fields (none unless a test gives some). */
const serveFields = (...fields: unknown[]) =>
  server.use(http.get('*/api/v1/custom-fields/', () => HttpResponse.json(page(fields))));
beforeEach(() => serveFields());

const as = (...codes: string[]) =>
  serveMe(meFixture({ permissions: codes.map((c) => perm(c, { everything: true })) }));
const VIEW = 'warehouses.warehouse.view';

describe('WarehousesPage', () => {
  it('lists the warehouses in scope and offers New only with the create permission', async () => {
    as(VIEW);
    server.use(
      http.get('*/api/v1/warehouses/', () =>
        HttpResponse.json(page([wh(), wh({ id: 'w2', code: 'WH-B', name_en: 'Depot' })])),
      ),
    );
    renderApp(<WarehousesPage />, '/warehouses');
    expect(await screen.findByText('Central Store', {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText('Depot')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New warehouse' })).not.toBeInTheDocument();
  });

  it('creates a warehouse and goes to its page', async () => {
    as(VIEW, 'warehouses.warehouse.create');
    let body: unknown;
    server.use(
      http.get('*/api/v1/warehouses/', () => HttpResponse.json(page([]))),
      http.get('*/api/v1/org-units/tree/', () => HttpResponse.json([])),
      http.post('*/api/v1/warehouses/', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(wh({ id: 'w9', code: 'WH-Z' }), { status: 201 });
      }),
    );
    const u = userEvent.setup();
    renderApp(
      <Routes>
        <Route path="/warehouses" element={<WarehousesPage />} />
        <Route path="/warehouses/:id" element={<div>detail page</div>} />
      </Routes>,
      '/warehouses',
    );
    await screen.findByText('No warehouses yet', {}, SLOW);
    await u.click((await screen.findAllByRole('button', { name: 'New warehouse' }))[0]!);
    const dialog = await screen.findByRole('dialog');
    await u.type(within(dialog).getByLabelText('Code'), 'WH-Z');
    await u.type(within(dialog).getByLabelText('Name (English)'), 'Zed store');
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(body).toMatchObject({ code: 'WH-Z', name_en: 'Zed store' }));
    expect(await screen.findByText('detail page')).toBeInTheDocument();
  });

  it('shows the empty and the error state', async () => {
    as(VIEW);
    server.use(http.get('*/api/v1/warehouses/', () => HttpResponse.json(page([]))));
    const first = renderApp(<WarehousesPage />, '/warehouses');
    expect(await screen.findByText('No warehouses yet', {}, SLOW)).toBeInTheDocument();
    first.unmount();
    server.use(
      http.get('*/api/v1/warehouses/', () =>
        HttpResponse.json({ error: { code: 'server_error', message: 'x' } }, { status: 500 }),
      ),
    );
    renderApp(<WarehousesPage />, '/warehouses');
    expect(await screen.findByText('Could not load the list', {}, SLOW)).toBeInTheDocument();
  });

  it('is in Bangla when the language is Bangla', async () => {
    as(VIEW);
    await i18n.changeLanguage('bn');
    server.use(http.get('*/api/v1/warehouses/', () => HttpResponse.json(page([wh()]))));
    renderApp(<WarehousesPage />, '/warehouses');
    expect((await screen.findAllByText('কেন্দ্রীয় ভান্ডার', {}, SLOW)).length).toBeGreaterThan(0);
    expect(screen.getByRole('heading', { name: 'গুদাম' })).toBeInTheDocument();
  });
});

function serveDetail(over: { warehouse?: object; tree?: object[] } = {}) {
  server.use(
    http.get('*/api/v1/warehouses/w1/', () => HttpResponse.json(wh(over.warehouse))),
    http.get('*/api/v1/warehouses/w1/locations/', () =>
      HttpResponse.json(
        over.tree ?? [
          loc({
            children: [
              loc({
                id: 'l2',
                parent: 'l1',
                code: '01',
                full_code: 'A-01',
                name_en: 'Aisle one',
                depth: 2,
                level_name_en: 'Aisle',
              }),
            ],
          }),
          loc({
            id: 'l3',
            code: 'RECEIVING',
            full_code: 'RECEIVING',
            name_en: 'Receiving',
            system_type: 'RECEIVING',
          }),
        ],
      ),
    ),
    http.get('*/api/v1/location-levels/', () => HttpResponse.json(levels)),
    http.get('*/api/v1/audit-logs/', () => HttpResponse.json({ results: [], next: null })),
  );
}
const renderDetail = (tab = '') =>
  renderApp(
    <Routes>
      <Route path="/warehouses/:id" element={<WarehouseDetailPage />} />
    </Routes>,
    `/warehouses/w1${tab}`,
  );

describe('warehouse custom fields', () => {
  it('asks for the values in the form and sends them with the warehouse', async () => {
    as(VIEW, 'warehouses.warehouse.create');
    serveFields(fireField);
    let body: Record<string, unknown> = {};
    server.use(
      http.get('*/api/v1/warehouses/', () => HttpResponse.json(page([]))),
      http.get('*/api/v1/org-units/tree/', () => HttpResponse.json([])),
      http.post('*/api/v1/warehouses/', async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(wh({ id: 'w9', code: 'WH-Z' }), { status: 201 });
      }),
    );
    const u = userEvent.setup();
    renderApp(
      <Routes>
        <Route path="/warehouses" element={<WarehousesPage />} />
        <Route path="/warehouses/:id" element={<div>detail page</div>} />
      </Routes>,
      '/warehouses',
    );
    await u.click((await screen.findAllByRole('button', { name: 'New warehouse' }))[0]!);
    const dialog = await screen.findByRole('dialog');
    await u.type(within(dialog).getByLabelText('Code'), 'WH-Z');
    await u.type(within(dialog).getByLabelText('Name (English)'), 'Zed store');
    await u.type(await within(dialog).findByLabelText('Fire certificate'), 'FC-7');
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(body.custom_fields).toEqual({ fire_cert: 'FC-7' }));
  });

  it('shows the values on the warehouse page', async () => {
    as(VIEW);
    serveFields(fireField);
    server.use(
      http.get('*/api/v1/warehouses/w1/', () =>
        HttpResponse.json(wh({ custom_fields: { fire_cert: 'FC-7' } })),
      ),
      http.get('*/api/v1/warehouses/w1/locations/', () => HttpResponse.json([])),
    );
    renderApp(
      <Routes>
        <Route path="/warehouses/:id" element={<WarehouseDetailPage />} />
      </Routes>,
      '/warehouses/w1',
    );
    expect(await screen.findByText('Fire certificate', {}, SLOW)).toBeInTheDocument();
    expect(screen.getByText('FC-7')).toBeInTheDocument();
  });
});

describe('WarehouseDetailPage', () => {
  it("shows the location tree with system places marked, and a place's capacity", async () => {
    as(VIEW);
    serveDetail({
      tree: [loc({ capacity_qty: '100.000000', capacity_uom: 'u1', capacity_uom_code: 'PCS' })],
    });
    const u = userEvent.setup();
    renderDetail();
    expect(
      await screen.findByRole('heading', { name: /WH-A · Central Store/ }, SLOW),
    ).toBeInTheDocument();
    expect(await screen.findByText('Zone › Aisle')).toBeInTheDocument();
    await u.click(await screen.findByText(/General stores/));
    expect(await screen.findByText(/100 PCS/)).toBeInTheDocument();
    // read-only: no add / move buttons without the manage permission
    expect(screen.queryByRole('button', { name: 'Add many' })).not.toBeInTheDocument();
  });

  it('says "not found" for a warehouse outside the scope (404)', async () => {
    as(VIEW);
    server.use(
      http.get('*/api/v1/warehouses/w1/', () =>
        HttpResponse.json({ error: { code: 'not_found', message: 'Not found.' } }, { status: 404 }),
      ),
    );
    renderDetail();
    expect(await screen.findByText('Warehouse not found', {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByText('Central Store')).not.toBeInTheDocument();
  });

  it('lists exactly the team the server returns, grouped by role', async () => {
    as(VIEW, 'users.user.view');
    serveDetail();
    let asked: string | null = null;
    server.use(
      http.get('*/api/v1/warehouses/w1/team/', ({ request }) => {
        asked = new URL(request.url).searchParams.get('include_organization_wide');
        return HttpResponse.json([
          {
            role: {
              id: 'r1',
              code: 'STORE_KEEPER',
              name_en: 'Store Keeper',
              name_bn: 'স্টোর কিপার',
            },
            members: [
              {
                user: 'u1',
                username: 'abul',
                display_name: 'Abul Hossain',
                assignment: 'a1',
                scope_mode: 'WAREHOUSES',
                valid_from: null,
                valid_to: null,
              },
              {
                user: 'u2',
                username: 'moinal',
                display_name: 'Moinal Islam',
                assignment: 'a2',
                scope_mode: 'WAREHOUSES',
                valid_from: null,
                valid_to: '2027-06-30',
              },
            ],
          },
          {
            role: {
              id: 'r2',
              code: 'STORE_INCHARGE',
              name_en: 'Store In-Charge',
              name_bn: 'স্টোর ইনচার্জ',
            },
            members: [
              {
                user: 'u3',
                username: 'nazrul',
                display_name: 'Nazrul Karim',
                assignment: 'a3',
                scope_mode: 'ORG_UNIT',
                valid_from: null,
                valid_to: null,
              },
            ],
          },
        ]);
      }),
    );
    const u = userEvent.setup();
    renderDetail('?tab=team');
    await screen.findByText('Abul Hossain', {}, SLOW);
    const rows = screen.getAllByRole('row');
    const text = rows.map((r) => r.textContent);
    expect(text.some((x) => x?.includes('Abul Hossain') && x.includes('Store Keeper'))).toBe(true);
    expect(text.some((x) => x?.includes('Moinal Islam') && x.includes('2027-06-30'))).toBe(true);
    expect(text.some((x) => x?.includes('Nazrul Karim') && x.includes('Organization unit'))).toBe(
      true,
    );
    expect(text.filter((x) => /abul|moinal|nazrul/.test(x ?? ''))).toHaveLength(3); // exactly these three
    expect(screen.getByRole('link', { name: 'Abul Hossain' })).toHaveAttribute(
      'href',
      '/admin/users/u1',
    );
    expect(asked).toBeNull();
    await u.click(screen.getByRole('switch', { name: 'Include organization-wide roles' }));
    await waitFor(() => expect(asked).toBe('1'));
  });

  it('shows the empty and the error state of the team', async () => {
    as(VIEW);
    serveDetail();
    server.use(http.get('*/api/v1/warehouses/w1/team/', () => HttpResponse.json([])));
    const first = renderDetail('?tab=team');
    expect(await screen.findByText('Nobody is assigned here', {}, SLOW)).toBeInTheDocument();
    first.unmount();
    server.use(
      http.get('*/api/v1/warehouses/w1/team/', () =>
        HttpResponse.json({ error: { code: 'server_error', message: 'x' } }, { status: 500 }),
      ),
    );
    renderDetail('?tab=team');
    expect(await screen.findByText('Could not load the team', {}, SLOW)).toBeInTheDocument();
  });

  it('edits a policy inline and sends only what the API takes', async () => {
    as(VIEW, 'warehouses.policy.manage');
    serveDetail();
    let body: Record<string, unknown> = {};
    const policy = {
      id: 'p1',
      item: 'i1',
      item_code: 'PAP-00001',
      item_name_en: 'A4 Paper',
      item_name_bn: 'এ৪ কাগজ',
      warehouse: 'w1',
      warehouse_code: 'WH-A',
      is_allowed: true,
      min_qty: '20.000000',
      max_qty: '200.000000',
      reorder_point: '50.000000',
      reorder_qty: '100.000000',
      lead_time_days: 7,
      default_location: null,
      default_location_code: null,
      abc_class: 'A',
    };
    server.use(
      http.get('*/api/v1/item-warehouse-policies/', () => HttpResponse.json(page([policy]))),
      http.get('*/api/v1/item-type-warehouse-rules/', () => HttpResponse.json(page([]))),
      http.patch('*/api/v1/item-warehouse-policies/p1/', async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(policy);
      }),
    );
    const u = userEvent.setup();
    renderDetail('?tab=policies');
    await u.click(await screen.findByRole('button', { name: 'Edit' }, SLOW));
    const min = screen.getByRole('spinbutton', { name: 'Minimum' });
    await u.clear(min);
    await u.type(min, '30');
    await u.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(body).toMatchObject({ min_qty: '30', max_qty: '200', is_allowed: true }),
    );
    expect(body).not.toHaveProperty('item');
    expect(body).not.toHaveProperty('warehouse');
  });

  it('lists the type rules, blocks a type, switches a rule and removes it', async () => {
    as(VIEW, 'warehouses.policy.manage');
    serveDetail();
    const rule = {
      id: 'tr1',
      item_type: 't1',
      item_type_code: 'CHEM',
      item_type_name_en: 'Chemicals',
      warehouse: 'w1',
      warehouse_code: 'WH-A',
      is_allowed: false,
    };
    const seen: { created?: unknown; patched?: unknown; deleted?: boolean } = {};
    server.use(
      http.get('*/api/v1/item-warehouse-policies/', () => HttpResponse.json(page([]))),
      http.get('*/api/v1/item-type-warehouse-rules/', () => HttpResponse.json(page([rule]))),
      http.get('*/api/v1/item-types/', () =>
        HttpResponse.json(page([{ id: 't2', code: 'FUEL', name_en: 'Fuel', is_active: true }])),
      ),
      http.post('*/api/v1/item-type-warehouse-rules/', async ({ request }) => {
        seen.created = await request.json();
        return HttpResponse.json({ ...rule, id: 'tr2' }, { status: 201 });
      }),
      http.patch('*/api/v1/item-type-warehouse-rules/tr1/', async ({ request }) => {
        seen.patched = await request.json();
        return HttpResponse.json({ ...rule, is_allowed: true });
      }),
      http.delete('*/api/v1/item-type-warehouse-rules/tr1/', () => {
        seen.deleted = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const u = userEvent.setup();
    renderDetail('?tab=policies');
    expect(await screen.findByText(/Chemicals/, {}, SLOW)).toBeInTheDocument();
    // block a type
    await u.click(screen.getByRole('combobox'));
    await u.click(await screen.findByText(/Fuel/));
    await u.click(screen.getByRole('button', { name: 'Do not allow here' }));
    await waitFor(() =>
      expect(seen.created).toMatchObject({ item_type: 't2', warehouse: 'w1', is_allowed: false }),
    );
    // allow the listed type again, then remove its rule
    await u.click(screen.getByRole('switch', { name: /CHEM/ }));
    await waitFor(() => expect(seen.patched).toEqual({ is_allowed: true }));
    const row = screen.getByText(/Chemicals/).closest('tr') as HTMLElement;
    await u.click(within(row).getByRole('button', { name: 'Remove' }));
    await waitFor(() => expect(seen.deleted).toBe(true));
  });

  it('hides policy editing without the permission', async () => {
    as(VIEW);
    serveDetail();
    server.use(
      http.get('*/api/v1/item-warehouse-policies/', () => HttpResponse.json(page([]))),
      http.get('*/api/v1/item-type-warehouse-rules/', () => HttpResponse.json(page([]))),
    );
    renderDetail('?tab=policies');
    expect(await screen.findByText('No item policies', {}, SLOW)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add policy' })).not.toBeInTheDocument();
  });
});

describe('location tree: drag to move', () => {
  const MANAGE = 'warehouses.location.manage';
  const tree = () => [
    loc({
      children: [
        loc({
          id: 'l2',
          parent: 'l1',
          code: '01',
          full_code: 'A-01',
          name_en: 'Aisle one',
          depth: 2,
          level_name_en: 'Aisle',
        }),
      ],
    }),
    loc({ id: 'l4', code: 'B', full_code: 'B', name_en: 'Second stores' }),
    loc({
      id: 'l3',
      code: 'RECEIVING',
      full_code: 'RECEIVING',
      name_en: 'Receiving',
      system_type: 'RECEIVING',
    }),
  ];
  /** The row of the tree node whose text matches (rc-tree puts the drag events on it). */
  const nodeOf = (text: RegExp) => {
    const row = screen.getByText(text).closest('.ant-tree-treenode');
    if (!row) throw new Error(`no tree node for ${text}`);
    return row;
  };
  // jsdom has no layout: give every box a height so rc-tree can place the pointer in the target's lower half
  const box = { top: 0, height: 30, bottom: 30, left: 0, right: 200, width: 200, x: 0, y: 0 };
  let rectSpy: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    rectSpy = vi
      .spyOn(Element.prototype, 'getBoundingClientRect')
      .mockReturnValue({ ...box, toJSON: () => box });
  });
  afterEach(() => rectSpy.mockRestore());

  const serveMove = () => {
    const moves: { id: string; body: unknown }[] = [];
    server.use(
      http.post('*/api/v1/locations/:id/move/', async ({ request, params }) => {
        moves.push({ id: String(params.id), body: await request.json() });
        return HttpResponse.json(loc());
      }),
    );
    return moves;
  };
  // rc-tree reads "inside" or "beside" from how far the pointer moved left of where the drag began (jsdom has
  // no indent, so a move of 12 px or more to the left means a drop beside the target, on its own level).
  // jsdom has no DragEvent either, so the pointer position is put on the event by hand.
  const fire = (
    kind: 'dragStart' | 'dragEnter' | 'dragOver' | 'drop' | 'dragEnd',
    on: Element,
    x: number,
  ) => {
    const event = createEvent[kind](on);
    Object.defineProperty(event, 'clientX', { value: x });
    Object.defineProperty(event, 'clientY', { value: 15 });
    fireEvent(on, event);
  };
  const drag = (from: Element, to: Element, beside = false) => {
    const x = beside ? -100 : 0;
    fire('dragStart', from, 0);
    fire('dragEnter', to, x);
    fire('dragOver', to, x);
    fire('drop', to, x);
    fire('dragEnd', from, x);
  };

  it('moves a place into the one it is dropped on, by the same endpoint as the Move dialog', async () => {
    as(VIEW, MANAGE);
    serveDetail({ tree: tree() });
    const moves = serveMove();
    renderDetail();
    await screen.findByText(/Aisle one/, {}, SLOW);
    drag(nodeOf(/Aisle one/), nodeOf(/Second stores/));
    await waitFor(() => expect(moves).toEqual([{ id: 'l2', body: { parent: 'l4' } }]));
  });

  it('moves a place to the top level when it is dropped in the gap beside a top-level place', async () => {
    as(VIEW, MANAGE);
    serveDetail({ tree: tree() });
    const moves = serveMove();
    renderDetail();
    await screen.findByText(/Aisle one/, {}, SLOW);
    drag(nodeOf(/Aisle one/), nodeOf(/Second stores/), true);
    await waitFor(() => expect(moves).toEqual([{ id: 'l2', body: { parent: null } }]));
  });

  it('does nothing when a place is dropped where it already is', async () => {
    as(VIEW, MANAGE);
    serveDetail({ tree: tree() });
    const moves = serveMove();
    renderDetail();
    await screen.findByText(/Aisle one/, {}, SLOW);
    drag(nodeOf(/Aisle one/), nodeOf(/General stores/)); // its own parent
    await new Promise((r) => setTimeout(r, 100));
    expect(moves).toEqual([]);
  });

  it('cannot drag a system place, and nothing is draggable without the manage permission', async () => {
    as(VIEW, MANAGE);
    serveDetail({ tree: tree() });
    const moves = serveMove();
    const view = renderDetail();
    await screen.findByText(/Receiving/, {}, SLOW);
    expect(nodeOf(/Second stores/)).toHaveAttribute('draggable', 'true');
    expect(nodeOf(/Receiving/)).toHaveAttribute('draggable', 'false');
    drag(nodeOf(/Receiving/), nodeOf(/Second stores/));
    await new Promise((r) => setTimeout(r, 100));
    expect(moves).toEqual([]);
    view.unmount();

    as(VIEW);
    serveDetail({ tree: tree() });
    renderDetail();
    await screen.findByText(/Second stores/, {}, SLOW);
    expect(nodeOf(/Second stores/)).not.toHaveAttribute('draggable', 'true');
  });
});

describe('editing a location', () => {
  it('sends the changed name, flag and weight capacity, and never the code', async () => {
    as(VIEW, 'warehouses.location.manage');
    serveDetail({ tree: [loc()] });
    let patch: Record<string, unknown> | null = null;
    server.use(
      http.patch('*/api/v1/locations/l1/', async ({ request }) => {
        patch = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(loc());
      }),
    );
    const u = userEvent.setup();
    renderDetail();
    await u.click(await screen.findByText(/General stores/, {}, SLOW));
    await u.click(await screen.findByRole('button', { name: 'Edit' }));
    const dialog = await screen.findByRole('dialog');
    const name = within(dialog).getByLabelText('Name (English)');
    await u.clear(name);
    await u.type(name, 'Main stores');
    await u.click(within(dialog).getByRole('switch', { name: 'Pickable' }));
    await u.type(within(dialog).getByLabelText('Capacity (kg)'), '250');
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(patch).not.toBeNull());
    expect(patch).toMatchObject({
      name_en: 'Main stores',
      is_pickable: false,
      is_receivable: true,
      capacity_weight: '250',
      status: 'ACTIVE',
    });
    expect(patch).not.toHaveProperty('code');
  });
});

describe('adding the first place inside another', () => {
  it('shows the new child at once: a parent that had no children is not left folded', async () => {
    as(VIEW, 'warehouses.location.manage');
    let made = false;
    const child = loc({
      id: 'l9',
      parent: 'l1',
      code: 'R1',
      full_code: 'A-R1',
      name_en: 'Rack one',
      depth: 2,
      level_name_en: 'Aisle',
    });
    server.use(
      http.get('*/api/v1/warehouses/w1/', () => HttpResponse.json(wh())),
      http.get('*/api/v1/warehouses/w1/locations/', () =>
        HttpResponse.json([loc({ children: made ? [child] : [] })]),
      ),
      http.get('*/api/v1/location-levels/', () => HttpResponse.json(levels)),
      http.get('*/api/v1/uoms/', () => HttpResponse.json(page([]))),
      http.get('*/api/v1/audit-logs/', () => HttpResponse.json({ results: [], next: null })),
      http.post('*/api/v1/locations/', () => {
        made = true;
        return HttpResponse.json(child, { status: 201 });
      }),
    );
    const u = userEvent.setup();
    renderDetail();
    await u.click(await screen.findByText(/General stores/, {}, SLOW));
    await u.click(await screen.findByRole('button', { name: 'Add inside selected' }));
    const dialog = await screen.findByRole('dialog');
    await u.type(within(dialog).getByLabelText('Code'), 'R1');
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/Rack one/, {}, SLOW)).toBeInTheDocument();
  });
});

describe('useTypeRules', () => {
  const rule = (n: number) => ({
    id: `r${n}`,
    item_type: `t${n}`,
    item_type_code: `T${n}`,
    item_type_name_en: `Type ${n}`,
    warehouse: 'w1',
    is_allowed: false,
  });

  function Count() {
    const rules = useTypeRules('w1');
    return <div data-testid="n">{rules.data ? rules.data.results.length : 'loading'}</div>;
  }

  it('reads every page, not only the first 200 rules', async () => {
    as(VIEW);
    const asked: string[] = [];
    server.use(
      http.get('*/api/v1/item-type-warehouse-rules/', ({ request }) => {
        const page = Number(new URL(request.url).searchParams.get('page') ?? '1');
        asked.push(String(page));
        const all = Array.from({ length: 230 }, (_, i) => rule(i + 1));
        const rows = page === 1 ? all.slice(0, 200) : all.slice(200);
        return HttpResponse.json({
          count: 230,
          next: page === 1 ? 'http://x/?page=2' : null,
          previous: null,
          results: rows,
        });
      }),
    );
    renderApp(<Count />);
    await waitFor(() => expect(screen.getByTestId('n')).toHaveTextContent('230'), SLOW);
    expect(asked).toEqual(['1', '2']);
  });
});

describe('LevelsPage', () => {
  const serveLevels = (rows: object[]) =>
    server.use(
      http.get('*/api/v1/location-levels/', () => HttpResponse.json(rows)),
      http.get('*/api/v1/warehouses/', () => HttpResponse.json(page([]))),
    );

  it('lists the level names of the organization and lets a manager edit them', async () => {
    as(VIEW, 'warehouses.location.manage');
    serveLevels(levels);
    renderApp(<LevelsPage />, '/warehouses/levels');
    expect(await screen.findByDisplayValue('Zone', {}, SLOW)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByDisplayValue('Zone')).toBeEnabled(), SLOW);
    expect(screen.getByDisplayValue('Aisle')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Add a level' })).toBeInTheDocument();
  });

  it('says so when there are no levels yet, and still offers to add one', async () => {
    as(VIEW, 'warehouses.location.manage');
    serveLevels([]);
    renderApp(<LevelsPage />, '/warehouses/levels');
    expect(await screen.findByText('No level names yet', {}, SLOW)).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Add a level' })).toBeInTheDocument();
  });

  it('shows the error state when the server does not answer', async () => {
    as(VIEW, 'warehouses.location.manage');
    server.use(
      http.get('*/api/v1/location-levels/', () => HttpResponse.json({}, { status: 500 })),
      http.get('*/api/v1/warehouses/', () => HttpResponse.json(page([]))),
    );
    renderApp(<LevelsPage />, '/warehouses/levels');
    expect(await screen.findByText('Could not load the level names', {}, SLOW)).toBeInTheDocument();
  });
});

describe('BulkLocationsDialog', () => {
  it('says "1 location" in the singular and "50 locations" in the plural', async () => {
    as(VIEW, 'warehouses.location.manage');
    server.use(
      http.get('*/api/v1/warehouses/w1/locations/', () => HttpResponse.json([])),
      http.get('*/api/v1/location-levels/', () => HttpResponse.json(levels)),
      http.post('*/api/v1/locations/bulk/', async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({
          count: body.preview === true ? 0 : 1,
          existing: 0,
          preview: body.preview === true,
          full_codes: ['Z01'],
        });
      }),
    );
    const u = userEvent.setup();
    renderApp(
      <BulkLocationsDialog warehouse={wh() as never} parent={null} onClose={() => undefined} />,
    );
    const dialog = await screen.findByRole('dialog');
    await u.type(within(dialog).getByLabelText('Prefix'), 'Z');
    await u.click(within(dialog).getByRole('button', { name: 'Check' }));
    expect(await screen.findByText('1 location would be created.')).toBeInTheDocument();
    await u.click(within(dialog).getByRole('button', { name: 'Create' }));
    expect(await screen.findByText('1 location created.')).toBeInTheDocument();
  });

  it('checks, then creates 50 locations from one numbered range', async () => {
    as(VIEW, 'warehouses.location.manage');
    const calls: Record<string, unknown>[] = [];
    server.use(
      http.get('*/api/v1/warehouses/w1/locations/', () => HttpResponse.json([])),
      http.get('*/api/v1/location-levels/', () => HttpResponse.json(levels)),
      http.post('*/api/v1/locations/bulk/', async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        calls.push(body);
        return HttpResponse.json({
          count: body.preview === true ? 0 : 50, // a check writes nothing, so it counts none
          existing: 0,
          preview: body.preview === true,
          full_codes: Array.from({ length: 50 }, (_, i) => `Z${String(i + 1).padStart(2, '0')}`),
        });
      }),
    );
    const u = userEvent.setup();
    renderApp(
      <BulkLocationsDialog warehouse={wh() as never} parent={null} onClose={() => undefined} />,
    );
    const dialog = await screen.findByRole('dialog');
    await u.type(within(dialog).getByLabelText('Prefix'), 'Z');
    const end = within(dialog).getByLabelText('To');
    await u.clear(end);
    await u.type(end, '50');
    const width = within(dialog).getByLabelText('Digits (zero padding)');
    await u.clear(width);
    await u.type(width, '2');
    await u.click(within(dialog).getByRole('button', { name: 'Check' }));
    expect(await screen.findByText('50 locations would be created.')).toBeInTheDocument();
    expect(calls[0]).toMatchObject({
      preview: true,
      warehouse: 'w1',
      levels: [{ prefix: 'Z', start: 1, end: 50, width: 2 }],
    });
    await u.click(within(dialog).getByRole('button', { name: 'Create' }));
    expect(await screen.findByText('50 locations created.')).toBeInTheDocument();
    expect(calls[1]).toMatchObject({ preview: false });
  });

  it("shows the server's reason when it refuses", async () => {
    as(VIEW, 'warehouses.location.manage');
    server.use(
      http.get('*/api/v1/warehouses/w1/locations/', () => HttpResponse.json([])),
      http.get('*/api/v1/location-levels/', () => HttpResponse.json(levels)),
      http.post('*/api/v1/locations/bulk/', () =>
        HttpResponse.json(
          {
            error: {
              code: 'duplicate_code',
              message: '3 codes already exist.',
              message_en: '3 codes already exist.',
            },
          },
          { status: 409 },
        ),
      ),
    );
    const u = userEvent.setup();
    renderApp(
      <BulkLocationsDialog warehouse={wh() as never} parent={null} onClose={() => undefined} />,
    );
    const dialog = await screen.findByRole('dialog');
    await u.click(within(dialog).getByRole('button', { name: 'Create' }));
    expect(await screen.findByText('3 codes already exist.')).toBeInTheDocument();
  });
});

describe('role assignments with warehouses', () => {
  it('offers the Warehouses scope and sends the chosen warehouses', async () => {
    as('rbac.role.view', 'rbac.assignment.manage', VIEW);
    let body: Record<string, unknown> = {};
    server.use(
      http.get('*/api/v1/roles/', () => HttpResponse.json(page([]))),
      http.get('*/api/v1/warehouses/', () =>
        HttpResponse.json(page([wh(), wh({ id: 'w2', code: 'WH-B', name_en: 'Depot' })])),
      ),
      http.post('*/api/v1/role-assignments/', async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 'a1' }, { status: 201 });
      }),
    );
    const u = userEvent.setup();
    renderApp(
      <AssignModal
        open
        user={{ id: 'u1', username: 'abul', display_name: 'Abul' }}
        role={{ id: 'r1', name_en: 'Store Keeper', name_bn: '' }}
        onClose={() => undefined}
      />,
    );
    const dialog = await screen.findByRole('dialog');
    await u.click(within(dialog).getByRole('combobox', { name: 'Scope' }));
    await u.click(await screen.findByTitle('Warehouses'));
    // a list is required
    await u.click(within(dialog).getByRole('button', { name: 'Assign' }));
    expect(await screen.findByText('Choose at least one warehouse.')).toBeInTheDocument();
    await u.click(within(dialog).getByRole('combobox', { name: 'Warehouses' }));
    await u.click(await screen.findByTitle('WH-A · Central Store'));
    await u.click(await screen.findByTitle('WH-B · Depot'));
    await u.click(within(dialog).getByRole('button', { name: 'Assign' }));
    await waitFor(() =>
      expect(body).toMatchObject({
        user: 'u1',
        role: 'r1',
        scope_mode: 'WAREHOUSES',
        warehouses: ['w1', 'w2'],
      }),
    );
  });

  it('shows one chip per warehouse code', () => {
    renderApp(
      <ScopeChip
        assignment={{
          scope_mode: 'WAREHOUSES',
          org_unit: null,
          warehouses: [
            { id: 'w1', code: 'WH-A' },
            { id: 'w2', code: 'WH-B' },
          ],
        }}
      />,
    );
    expect(screen.getByText('WH-A')).toBeInTheDocument();
    expect(screen.getByText('WH-B')).toBeInTheDocument();
  });
  it('names what a unit scope adds and leaves out (CR-104)', () => {
    renderApp(
      <ScopeChip
        assignment={{
          scope_mode: 'ORG_UNIT',
          org_unit: 'u1',
          extra_warehouses: [{ id: 'w1', code: 'WH-B' }],
          excluded_warehouses: [{ id: 'w2', code: 'WH-C' }],
        }}
      />,
    );
    expect(screen.getByText('+ WH-B')).toBeInTheDocument();
    expect(screen.getByText('except WH-C')).toBeInTheDocument();
  });
});
