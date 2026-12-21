import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { Route, Routes } from 'react-router';
import i18n from '@/i18n';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import EmployeesPage from './EmployeesPage';
import PreferencesPage from './PreferencesPage';
import ProfilePage from './ProfilePage';
import UserDetailPage from './UserDetailPage';
import UsersPage from './UsersPage';

const user = (over = {}) => ({
  id: 'u2',
  username: 'abul',
  email: 'abul@x.test',
  display_name: 'Abul Hossain',
  is_active: true,
  is_super_admin: false,
  last_login_at: null,
  designation: 'Keeper',
  phone: '',
  photo_path: '',
  org_unit: null,
  employee: null,
  ...over,
});

const admin = () =>
  serveMe(
    meFixture({
      permissions: [
        'users.user.view',
        'users.user.create',
        'users.user.edit',
        'users.user.deactivate',
        'users.user.reset_password',
        'users.employee.view',
        'users.employee.manage',
        'rbac.assignment.manage',
        'rbac.role.view',
      ].map((c) => perm(c)),
    }),
  );

const quiet = () =>
  server.use(
    http.get('*/api/v1/roles/', () =>
      HttpResponse.json(
        page([
          {
            id: 'r1',
            code: 'KEEPER',
            name_en: 'Keeper',
            name_bn: 'কিপার',
            permissions: [],
            is_active: true,
          },
        ]),
      ),
    ),
    http.get('*/api/v1/org-units/tree/', () => HttpResponse.json([])),
  );

describe('UsersPage', () => {
  it('shows loading, then the users; filters are sent to the server', async () => {
    admin();
    quiet();
    const queries: string[] = [];
    server.use(
      http.get('*/api/v1/users/', ({ request }) => {
        queries.push(new URL(request.url).search);
        return HttpResponse.json(page([user()]));
      }),
    );
    renderApp(<UsersPage />);
    expect(await screen.findByText('Abul Hossain')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'New user' })).toBeInTheDocument();
    const status = screen.getByRole('combobox', { name: 'Status' });
    await userEvent.click(status);
    await userEvent.click(await screen.findByTitle('Inactive'));
    await waitFor(() => expect(queries.some((q) => q.includes('is_active=false'))).toBe(true));
    const search = screen.getByRole('searchbox', { name: /Search by name/ });
    await userEvent.type(search, 'abu{Enter}');
    await waitFor(() => expect(queries.some((q) => q.includes('search=abu'))).toBe(true));
  });

  it('shows the empty state and hides “New user” without the create permission', async () => {
    serveMe(meFixture({ permissions: [perm('users.user.view')] }));
    quiet();
    server.use(http.get('*/api/v1/users/', () => HttpResponse.json(page([]))));
    renderApp(<UsersPage />);
    expect(await screen.findByText('No users found')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New user' })).not.toBeInTheDocument();
  });

  it('shows an error state with retry', async () => {
    admin();
    quiet();
    let calls = 0;
    server.use(
      http.get('*/api/v1/users/', () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ error: { code: 'server_error', message: 'x' } }, { status: 500 })
          : HttpResponse.json(page([user()]));
      }),
    );
    renderApp(<UsersPage />);
    expect(await screen.findByText('Could not load the list')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Abul Hossain')).toBeInTheDocument();
  });

  it('creates a user and shows a field error from the server under the field', async () => {
    admin();
    quiet();
    const bodies: object[] = [];
    server.use(
      http.get('*/api/v1/users/', () => HttpResponse.json(page([]))),
      http.post('*/api/v1/users/', async ({ request }) => {
        const body = (await request.json()) as { username: string };
        bodies.push(body);
        if (body.username === 'taken')
          return HttpResponse.json(
            {
              error: {
                code: 'validation_error',
                message: 'bad',
                message_en: 'bad',
                details: [
                  { field: 'username', code: 'duplicate', message: 'That username is taken.' },
                ],
              },
            },
            { status: 400 },
          );
        return HttpResponse.json(
          { ...user({ username: body.username }), invite_sent: true },
          { status: 201 },
        );
      }),
    );
    const u = userEvent.setup();
    renderApp(<UsersPage />);
    await u.click(await screen.findByRole('button', { name: 'New user' }));
    const dialog = await screen.findByRole('dialog');
    await u.type(within(dialog).getByLabelText('Username'), 'taken');
    await u.type(within(dialog).getByLabelText('Full name'), 'Taken Person');
    await u.type(within(dialog).getByLabelText('E-mail'), 't@x.test');
    await u.click(within(dialog).getByRole('button', { name: 'Create' }));
    expect(await within(dialog).findByText('That username is taken.')).toBeInTheDocument();
    await u.clear(within(dialog).getByLabelText('Username'));
    await u.type(within(dialog).getByLabelText('Username'), 'fresh');
    await u.click(within(dialog).getByRole('button', { name: 'Create' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(bodies[1]).toMatchObject({ username: 'fresh', send_invite: true });
    expect(JSON.stringify(bodies)).not.toMatch(/password/i); // the app never handles a password
  });

  it('works in Bangla', async () => {
    await i18n.changeLanguage('bn');
    admin();
    quiet();
    server.use(http.get('*/api/v1/users/', () => HttpResponse.json(page([]))));
    renderApp(<UsersPage />);
    expect(await screen.findByText('কোনো ব্যবহারকারী পাওয়া যায়নি')).toBeInTheDocument();
  });
});

function detail(extra: Parameters<typeof server.use>) {
  admin();
  quiet();
  server.use(...extra);
  return renderApp(
    <Routes>
      <Route path="/admin/users/:id" element={<UserDetailPage />} />
    </Routes>,
    '/admin/users/u2',
  );
}

describe('UserDetailPage', () => {
  const access = {
    user: 'u2',
    organization: 'org-a',
    is_super_admin: false,
    permissions: [perm('users.user.view')],
    assignments: [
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
    ],
  };

  it('shows the roles tab with scope chips and revokes an assignment', async () => {
    let revoked = false;
    detail([
      http.get('*/api/v1/users/u2/', () => HttpResponse.json(user())),
      http.get('*/api/v1/users/u2/effective-access/', () => HttpResponse.json(access)),
      http.delete('*/api/v1/role-assignments/a1/', () => {
        revoked = true;
        return HttpResponse.json({ ...access.assignments[0], is_active: false });
      }),
    ]);
    const u = userEvent.setup();
    expect(await screen.findByRole('heading', { name: 'Abul Hossain' })).toBeInTheDocument();
    await u.click(screen.getByRole('tab', { name: 'Roles' }));
    expect(await screen.findByText('KEEPER')).toBeInTheDocument();
    expect(screen.getByText('Whole organization')).toBeInTheDocument();
    await u.click(screen.getByRole('button', { name: 'Revoke' }));
    await waitFor(() => expect(revoked).toBe(true));
    // without the permissions the phase 2 tabs are not offered
    expect(screen.queryByRole('tab', { name: 'Sessions' })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'History' })).not.toBeInTheDocument();
  });

  it("the sessions tab lists the person's sessions and force-logs one out after confirmation", async () => {
    let ended = '';
    let filteredBy: string | null = null;
    detail([
      http.get('*/api/v1/users/u2/', () => HttpResponse.json(user())),
      http.get('*/api/v1/sessions/', ({ request }) => {
        filteredBy = new URL(request.url).searchParams.get('user');
        return HttpResponse.json({
          next: null,
          results: [
            {
              id: 's1',
              user: 'u2',
              username: 'abul',
              started_at: '2026-12-18T04:00:00Z',
              last_seen_at: '2026-12-18T05:00:00Z',
              ip: '10.0.0.7',
              user_agent: 'Firefox',
            },
          ],
        });
      }),
      http.post('*/api/v1/sessions/s1/force-logout/', () => {
        ended = 's1';
        return new HttpResponse(null, { status: 204 });
      }),
    ]);
    serveMe(
      meFixture({
        permissions: ['users.user.view', 'users.session.force_logout'].map((c) => perm(c)),
      }),
    );
    const u = userEvent.setup();
    await u.click(await screen.findByRole('tab', { name: 'Sessions' }));
    expect(await screen.findByText('10.0.0.7')).toBeInTheDocument();
    expect(filteredBy).toBe('u2');
    await u.click(screen.getByRole('button', { name: 'Force logout' }));
    const dialog = await screen.findByRole('dialog');
    const confirm = within(dialog).getByRole('button', { name: 'Force logout' });
    expect(confirm).toBeDisabled();
    expect(ended).toBe('');
    await u.type(within(dialog).getByRole('textbox'), 'abul');
    await u.click(confirm);
    await waitFor(() => expect(ended).toBe('s1'));
  });

  it('deactivating needs the username to be typed', async () => {
    let deactivated = false;
    detail([
      http.get('*/api/v1/users/u2/', () => HttpResponse.json(user())),
      http.post('*/api/v1/users/u2/deactivate/', () => {
        deactivated = true;
        return HttpResponse.json(user({ is_active: false }));
      }),
    ]);
    const u = userEvent.setup();
    await u.click(await screen.findByRole('button', { name: 'Deactivate' }));
    const dialog = await screen.findByRole('dialog');
    const ok = within(dialog).getByRole('button', { name: 'Confirm' });
    expect(ok).toBeDisabled();
    await u.type(within(dialog).getByLabelText('Type abul to confirm.'), 'abul');
    await u.click(ok);
    await waitFor(() => expect(deactivated).toBe(true));
  });

  it('shows a not-found state for another organization’s user (404)', async () => {
    detail([
      http.get('*/api/v1/users/u2/', () =>
        HttpResponse.json({ error: { code: 'not_found', message: 'Not found.' } }, { status: 404 }),
      ),
    ]);
    expect(await screen.findByText('User not found')).toBeInTheDocument();
  });
});

describe('EmployeesPage', () => {
  it('lists employees and hides write buttons for a reader', async () => {
    serveMe(meFixture({ permissions: [perm('users.employee.view')] }));
    quiet();
    server.use(
      http.get('*/api/v1/employees/', () =>
        HttpResponse.json(
          page([
            {
              id: 'e1',
              employee_no: 'E-001',
              name_en: 'Rahim Uddin',
              name_bn: '',
              designation: '',
              org_unit: null,
              phone: '',
              email: '',
              user: null,
              is_active: true,
            },
          ]),
        ),
      ),
    );
    renderApp(<EmployeesPage />);
    expect(await screen.findByText('Rahim Uddin')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New employee' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
  });

  it('creates an employee from the form and shows a server error under the field', async () => {
    serveMe(
      meFixture({ permissions: [perm('users.employee.view'), perm('users.employee.manage')] }),
    );
    quiet();
    const bodies: { employee_no: string; name_en: string }[] = [];
    server.use(
      http.get('*/api/v1/employees/', () => HttpResponse.json(page([]))),
      http.post('*/api/v1/employees/', async ({ request }) => {
        const body = (await request.json()) as { employee_no: string; name_en: string };
        bodies.push(body);
        if (body.employee_no === 'E-1')
          return HttpResponse.json(
            {
              error: {
                code: 'validation_error',
                message: 'bad',
                message_en: 'bad',
                details: [{ field: 'employee_no', code: 'duplicate', message: 'Number in use.' }],
              },
            },
            { status: 400 },
          );
        return HttpResponse.json({ id: 'e2', ...body }, { status: 201 });
      }),
    );
    const u = userEvent.setup();
    renderApp(<EmployeesPage />);
    await u.click(await screen.findByRole('button', { name: 'New employee' }));
    const dialog = await screen.findByRole('dialog');
    await u.type(within(dialog).getByLabelText('Employee no.'), 'E-1');
    await u.type(within(dialog).getByLabelText('Name (English)'), 'Rina Akter');
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    expect(await within(dialog).findByText('Number in use.')).toBeInTheDocument();
    await u.clear(within(dialog).getByLabelText('Employee no.'));
    await u.type(within(dialog).getByLabelText('Employee no.'), 'E-2');
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(bodies[1]).toMatchObject({ employee_no: 'E-2', name_en: 'Rina Akter' });
  });

  it('shows the empty state to a manager with a hint', async () => {
    serveMe(
      meFixture({ permissions: [perm('users.employee.view'), perm('users.employee.manage')] }),
    );
    quiet();
    server.use(http.get('*/api/v1/employees/', () => HttpResponse.json(page([]))));
    renderApp(<EmployeesPage />);
    expect(await screen.findByText('No employees found')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'New employee' })).toBeInTheDocument();
  });
});

describe('ProfilePage and PreferencesPage', () => {
  it('shows my profile', async () => {
    serveMe(meFixture());
    renderApp(<ProfilePage />);
    expect(await screen.findByText('alice')).toBeInTheDocument();
    expect(screen.getByText('Alpha Ltd')).toBeInTheDocument();
  });

  it('rejects a primary colour with too little contrast and saves a good one', async () => {
    const saved: object[] = [];
    const me = meFixture();
    server.use(
      http.get('*/api/v1/me/', () => HttpResponse.json(me)),
      http.patch('*/api/v1/me/preferences/', async ({ request }) => {
        const body = (await request.json()) as object;
        saved.push(body);
        return HttpResponse.json({ ...me.preferences, ...body });
      }),
    );
    const u = userEvent.setup();
    renderApp(<PreferencesPage />);
    const colour = await screen.findByRole('textbox', { name: 'Primary colour' });
    await u.type(colour, '#FFEE00');
    await u.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/Too light/)).toBeInTheDocument();
    expect(saved).toHaveLength(0);
    await u.clear(colour);
    await u.type(colour, '#2E7D32');
    await u.click(screen.getByRole('radio', { name: 'Dark' }));
    await u.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0]).toMatchObject({ theme: 'dark', primary_color: '#2E7D32' });
    expect(await screen.findByText('Preferences saved.')).toBeInTheDocument();
  });
});
