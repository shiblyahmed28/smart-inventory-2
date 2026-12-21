import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import i18n from '@/i18n';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import RolesPage from './RolesPage';

const role = (over = {}) => ({
  id: 'r1',
  code: 'KEEPER',
  name_en: 'Store Keeper',
  name_bn: 'স্টোর কিপার',
  description: '',
  is_system: true,
  is_customized: false,
  is_active: true,
  default_scope_type: 'WAREHOUSES',
  default_org_unit: null,
  permissions: ['users.user.view'],
  ...over,
});
const catalogue = [
  {
    code: 'users.user.view',
    module: 'users',
    name_en: 'View users',
    name_bn: 'ব্যবহারকারী দেখা',
    is_sensitive: false,
  },
  {
    code: 'users.user.reset_password',
    module: 'users',
    name_en: 'Reset passwords',
    name_bn: 'পাসওয়ার্ড রিসেট',
    is_sensitive: true,
  },
  {
    code: 'rbac.role.edit',
    module: 'rbac',
    name_en: 'Edit roles',
    name_bn: 'ভূমিকা সম্পাদনা',
    is_sensitive: true,
  },
];

function setup(
  codes: string[],
  handlers: Parameters<typeof server.use> = [],
  everywhere: string[] = [],
) {
  serveMe(
    meFixture({
      permissions: codes.map((c) => perm(c, everywhere.includes(c) ? { everything: true } : {})),
    }),
  );
  server.use(
    ...handlers, // first, so a test can replace one of the defaults below
    http.get('*/api/v1/roles/', () => HttpResponse.json(page([role()]))),
    http.get('*/api/v1/permissions/', () => HttpResponse.json(catalogue)),
    http.get('*/api/v1/role-assignments/', () =>
      HttpResponse.json(
        page([
          {
            id: 'a1',
            user: 'u2',
            username: 'abul',
            role: 'r1',
            role_code: 'KEEPER',
            scope_mode: 'ORGANIZATION',
            org_unit: null,
            valid_from: null,
            valid_to: null,
            reason: '',
            is_active: true,
            revoked_at: null,
          },
        ]),
      ),
    ),
    http.get('*/api/v1/org-units/tree/', () => HttpResponse.json([])),
  );
  return renderApp(<RolesPage />);
}

describe('RolesPage default warehouses', () => {
  it('shows the warehouses a WAREHOUSES role reaches by default, by code', async () => {
    setup(
      ['rbac.role.view', 'warehouses.warehouse.view'],
      [
        http.get('*/api/v1/roles/', () =>
          HttpResponse.json(page([role({ default_warehouses: ['w1', 'w2'] })])),
        ),
        http.get('*/api/v1/warehouses/', () =>
          HttpResponse.json(
            page([
              { id: 'w1', code: 'WH-A' },
              { id: 'w2', code: 'WH-B' },
              { id: 'w3', code: 'WH-C' },
            ]),
          ),
        ),
      ],
      ['warehouses.warehouse.view'],
    );
    await screen.findByRole('heading', { name: 'Store Keeper' });
    await waitFor(() => expect(document.body.textContent).toContain('warehouses: WH-A, WH-B'), {
      timeout: 5000,
    });
    expect(document.body.textContent).not.toContain('WH-C');
  });
});

describe('RolesPage', () => {
  it('shows the role, grouped permissions with SENSITIVE marks, and its assignments with scope chips', async () => {
    setup(['rbac.role.view', 'rbac.role.edit']);
    expect(await screen.findByRole('heading', { name: 'Store Keeper' })).toBeInTheDocument();
    expect(await screen.findByRole('checkbox', { name: /View users/ })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: /Reset passwords/ })).not.toBeChecked();
    expect(screen.getAllByText('Sensitive').length).toBe(2);
    expect(await screen.findByText('abul')).toBeInTheDocument();
    expect(screen.getByText('Whole organization')).toBeInTheDocument();
  });

  it('saves the changed permissions to the server', async () => {
    let body: unknown;
    setup(
      ['rbac.role.view', 'rbac.role.edit'],
      [
        http.put('*/api/v1/roles/r1/permissions/', async ({ request }) => {
          body = await request.json();
          return HttpResponse.json({
            permissions: (body as { permissions: string[] }).permissions,
          });
        }),
      ],
    );
    const u = userEvent.setup();
    // the first render of the role editor can be slow when the whole suite runs on every core
    const box = await screen.findByRole('checkbox', { name: /Reset passwords/ }, { timeout: 5000 });
    const save = screen.getByRole('button', { name: 'Save' });
    expect(save).toBeDisabled(); // nothing changed yet
    await u.click(box);
    await u.click(save);
    await waitFor(() =>
      expect(body).toEqual({ permissions: ['users.user.view', 'users.user.reset_password'] }),
    );
    expect(await screen.findByText('Role saved.')).toBeInTheDocument();
  });

  it('shows a cannot-grant error in the language the user reads now', async () => {
    const forbidden = () =>
      HttpResponse.json(
        {
          error: {
            code: 'cannot_grant',
            message: 'English text',
            message_en: 'You cannot grant a permission you do not hold.',
            message_bn: 'আপনার নিজের নেই এমন অনুমতি আপনি দিতে পারবেন না।',
          },
        },
        { status: 403 },
      );
    setup(
      ['rbac.role.view', 'rbac.role.edit'],
      [http.put('*/api/v1/roles/r1/permissions/', forbidden)],
    );
    const u = userEvent.setup();
    await u.click(await screen.findByRole('checkbox', { name: /Edit roles/ }));
    await u.click(screen.getByRole('button', { name: 'Save' }));
    expect(
      await screen.findByText('You cannot grant a permission you do not hold.'),
    ).toBeInTheDocument();
    await i18n.changeLanguage('bn');
    await u.click(await screen.findByRole('button', { name: 'সংরক্ষণ' }));
    expect(
      await screen.findByText('আপনার নিজের নেই এমন অনুমতি আপনি দিতে পারবেন না।'),
    ).toBeInTheDocument();
  });

  it('is read-only without the edit permission, and hides create / assign', async () => {
    setup(['rbac.role.view']);
    const box = await screen.findByRole('checkbox', { name: /View users/ });
    expect(box).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Save' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New role' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Assign' })).not.toBeInTheDocument();
  });

  it('filters the permission list', async () => {
    setup(['rbac.role.view']);
    await screen.findByRole('checkbox', { name: /View users/ });
    await userEvent.type(screen.getByRole('textbox', { name: 'Filter permissions…' }), 'reset');
    await waitFor(() =>
      expect(screen.queryByRole('checkbox', { name: /View users/ })).not.toBeInTheDocument(),
    );
    expect(screen.getByRole('checkbox', { name: /Reset passwords/ })).toBeInTheDocument();
  });

  it('assigns a role with an organization-unit scope', async () => {
    let body: unknown;
    setup(
      ['rbac.role.view', 'rbac.assignment.manage'],
      [
        http.get('*/api/v1/users/', () =>
          HttpResponse.json(page([{ id: 'u3', username: 'nazrul', display_name: 'Nazrul Islam' }])),
        ),
        http.post('*/api/v1/role-assignments/', async ({ request }) => {
          body = await request.json();
          return HttpResponse.json({ id: 'a2' }, { status: 201 });
        }),
      ],
    );
    const u = userEvent.setup();
    await u.click(await screen.findByRole('button', { name: 'Assign' }));
    const dialog = await screen.findByRole('dialog');
    await u.click(within(dialog).getByRole('combobox', { name: 'Person' }));
    await u.click(await screen.findByTitle('Nazrul Islam (nazrul)'));
    await u.click(within(dialog).getByRole('button', { name: 'Assign' }));
    await waitFor(() =>
      expect(body).toMatchObject({ user: 'u3', role: 'r1', scope_mode: 'ORGANIZATION' }),
    );
  });

  it('shows the empty and error states', async () => {
    serveMe(meFixture({ permissions: [perm('rbac.role.view')] }));
    server.use(http.get('*/api/v1/roles/', () => HttpResponse.json(page([]))));
    renderApp(<RolesPage />);
    expect(await screen.findByText('No roles yet')).toBeInTheDocument();
  });

  it('shows an error state when roles cannot be loaded', async () => {
    serveMe(meFixture({ permissions: [perm('rbac.role.view')] }));
    server.use(
      http.get('*/api/v1/roles/', () =>
        HttpResponse.json({ error: { code: 'server_error', message: 'x' } }, { status: 500 }),
      ),
    );
    renderApp(<RolesPage />);
    expect(await screen.findByText('Could not load roles')).toBeInTheDocument();
  });
});
