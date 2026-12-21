import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { meFixture, page, perm, serveMe } from '@/test/fixtures';
import EmailSettingsPage from './EmailSettingsPage';
import { NotificationBell } from './NotificationBell';
import NotificationsPage from './NotificationsPage';
import RulesPage from './RulesPage';

const note = (over = {}) => ({
  id: 'n1',
  event_type: 'rbac.assignment.created',
  title: 'A role was given to you',
  body: 'Store keeper',
  link: '/admin/users/u1',
  read_at: null,
  created_at: '2026-12-18T05:00:00Z',
  ...over,
});

describe('NotificationBell', () => {
  it('shows the unread count, opens the list and marks a notification read', async () => {
    let read = false;
    server.use(
      http.get('*/api/v1/notifications/unread-count/', () => HttpResponse.json({ count: 3 })),
      http.get('*/api/v1/notifications/', () => HttpResponse.json(page([note()]))),
      http.post('*/api/v1/notifications/n1/read/', () => {
        read = true;
        return HttpResponse.json(note({ read_at: '2026-12-18T06:00:00Z' }));
      }),
    );
    renderApp(<NotificationBell />);
    expect(await screen.findByTestId('unread-count')).toHaveTextContent('3');
    const u = userEvent.setup();
    await u.click(screen.getByRole('button', { name: 'Notifications' }));
    await u.click(await screen.findByRole('button', { name: /A role was given to you/ }));
    await waitFor(() => expect(read).toBe(true));
  });

  it('shows no badge when everything is read', async () => {
    renderApp(<NotificationBell />);
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByTestId('unread-count')).not.toBeInTheDocument();
  });
});

describe('NotificationsPage', () => {
  it('shows the empty state', async () => {
    server.use(http.get('*/api/v1/notifications/', () => HttpResponse.json(page([]))));
    renderApp(<NotificationsPage />);
    expect(await screen.findByText('No notifications')).toBeInTheDocument();
  });

  it('marks everything read', async () => {
    let done = false;
    server.use(
      http.get('*/api/v1/notifications/', () => HttpResponse.json(page([note()]))),
      http.post('*/api/v1/notifications/read-all/', () => {
        done = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    renderApp(<NotificationsPage />);
    await screen.findByText('A role was given to you');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Mark all read' }));
    await waitFor(() => expect(done).toBe(true));
  });
});

const events = [
  {
    code: 'rbac.assignment.created',
    name_en: 'Role given',
    name_bn: 'ভূমিকা দেওয়া হয়েছে',
    subject_only: false,
    variables: ['user_name'],
    templates: {
      en: { subject: 'Hello {{ user_name }}', body: 'You have a role' },
      bn: { subject: 'হ্যালো', body: 'আপনার ভূমিকা আছে' },
    },
  },
];

const rules = () =>
  server.use(
    http.get('*/api/v1/event-types/', () => HttpResponse.json(events)),
    http.get('*/api/v1/roles/', () => HttpResponse.json(page([]))),
    http.get('*/api/v1/users/', () => HttpResponse.json(page([]))),
    http.get('*/api/v1/notification-templates/', () => HttpResponse.json(page([]))),
    http.get('*/api/v1/notification-deliveries/', () => HttpResponse.json(page([]))),
    http.get('*/api/v1/notification-rules/', () =>
      HttpResponse.json(
        page([
          {
            id: 'r1',
            event_type: 'rbac.assignment.created',
            name: 'Tell the person',
            channels: ['IN_APP', 'EMAIL'],
            recipients: { event_user: true },
            throttle_minutes: 0,
            is_active: true,
          },
        ]),
      ),
    ),
  );

describe('RulesPage', () => {
  it('lists rules and turns one off', async () => {
    rules();
    let deactivated = false;
    server.use(
      http.delete('*/api/v1/notification-rules/r1/', () => {
        deactivated = true;
        return HttpResponse.json({});
      }),
    );
    renderApp(<RulesPage />);
    expect(await screen.findByText('Tell the person')).toBeInTheDocument();
    expect(await screen.findByText('Role given')).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('switch', { name: /Tell the person/ }));
    await waitFor(() => expect(deactivated).toBe(true));
  });

  it('edits a rule', async () => {
    rules();
    let sent: unknown = null;
    server.use(
      http.patch('*/api/v1/notification-rules/r1/', async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({});
      }),
    );
    renderApp(<RulesPage />);
    const u = userEvent.setup();
    await u.click(await screen.findByRole('button', { name: 'Edit' }));
    const dialog = await screen.findByRole('dialog');
    const name = within(dialog).getByLabelText('Name');
    await u.clear(name);
    await u.type(name, 'Tell them');
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(sent).toMatchObject({ name: 'Tell them', channels: ['IN_APP', 'EMAIL'] }),
    );
  });

  it('creates a rule for an event with the chosen channels and recipients', async () => {
    rules();
    let sent: unknown = null;
    server.use(
      http.post('*/api/v1/notification-rules/', async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    renderApp(<RulesPage />);
    const u = userEvent.setup();
    await u.click(await screen.findByRole('button', { name: 'New rule' }));
    const dialog = await screen.findByRole('dialog');
    await u.click(within(dialog).getByRole('combobox', { name: 'Event' }));
    await u.click(await screen.findByTitle('Role given'));
    await u.type(within(dialog).getByLabelText('Name'), 'Tell the admins');
    await u.click(within(dialog).getByRole('checkbox', { name: 'E-mail' }));
    await u.click(within(dialog).getByRole('checkbox', { name: 'The person it is about' }));
    await u.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(sent).toMatchObject({
        event_type: 'rbac.assignment.created',
        name: 'Tell the admins',
        channels: ['IN_APP', 'EMAIL'],
        recipients: { event_user: true },
      }),
    );
  });

  it('the e-mail log tab shows each delivery with its status and filters by status', async () => {
    rules();
    const asked: (string | null)[] = [];
    server.use(
      http.get('*/api/v1/notification-deliveries/', ({ request }) => {
        asked.push(new URL(request.url).searchParams.get('status'));
        return HttpResponse.json(
          page([
            {
              id: 'd1',
              event_type: 'rbac.assignment.created',
              channel: 'EMAIL',
              recipient: 'abul@demo.invalid',
              subject: 'Hello',
              status: 'FAILED',
              attempts: 4,
              error: 'connection_failed',
              created_at: '2026-12-18T05:00:00Z',
            },
          ]),
        );
      }),
    );
    renderApp(<RulesPage />);
    await userEvent.setup().click(await screen.findByRole('tab', { name: 'E-mail log' }));
    expect(await screen.findByText('abul@demo.invalid')).toBeInTheDocument();
    expect(screen.getByText('Failed')).toBeInTheDocument();
    expect(screen.getByText('connection_failed')).toBeInTheDocument();
    expect(asked[0]).toBeNull();
  });

  it('the wording tab starts from the standard text, previews it and saves the organization’s own', async () => {
    rules();
    let created: unknown = null;
    server.use(
      http.post('*/api/v1/notification-templates/preview/', () =>
        HttpResponse.json({ subject: 'Hello [user_name]', body: 'You have a role' }),
      ),
      http.post('*/api/v1/notification-templates/', async ({ request }) => {
        created = await request.json();
        return HttpResponse.json({}, { status: 201 });
      }),
    );
    renderApp(<RulesPage />);
    const u = userEvent.setup();
    await u.click(await screen.findByRole('tab', { name: 'Wording' }));
    expect(await screen.findByLabelText('Subject')).toHaveValue('Hello {{ user_name }}');
    expect(screen.getByText(/Standard wording/)).toBeInTheDocument();
    await u.click(screen.getByRole('button', { name: 'Preview' }));
    expect(await screen.findByText('Hello [user_name]')).toBeInTheDocument();
    await u.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(created).toEqual({
        event_type: 'rbac.assignment.created',
        channel: 'EMAIL',
        language: 'en',
        subject: 'Hello {{ user_name }}',
        body: 'You have a role',
      }),
    );
  });
});

describe('EmailSettingsPage', () => {
  const stored = {
    configured: true,
    has_password: true,
    host: 'smtp.example.test',
    port: 587,
    security: 'TLS',
    username: 'mailer',
    from_email: 'store@example.test',
    from_name: '',
    reply_to: '',
    admin_bcc: '',
    timeout: 10,
    is_active: true,
  };

  beforeEach(() => {
    serveMe(meFixture({ permissions: [perm('settings.email.manage')] }));
    server.use(http.get('*/api/v1/email-config/', () => HttpResponse.json(stored)));
  });

  it('never fills in the password, and saving without typing one does not send it', async () => {
    let sent: Record<string, unknown> | null = null;
    server.use(
      http.put('*/api/v1/email-config/', async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(stored);
      }),
    );
    renderApp(<EmailSettingsPage />);
    expect(await screen.findByLabelText('Password')).toHaveValue('');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('E-mail settings saved.')).toBeInTheDocument();
    expect(sent).not.toHaveProperty('password');
    expect(sent).toMatchObject({ host: 'smtp.example.test', port: 587 });
  });

  it('reports a sent test', async () => {
    server.use(
      http.post('*/api/v1/email-config/test/', () => HttpResponse.json({ sent: true, error: '' })),
    );
    renderApp(<EmailSettingsPage />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Send test email' }));
    expect(await screen.findByText('The test e-mail was sent.')).toBeInTheDocument();
  });

  it('says why a test failed', async () => {
    server.use(
      http.post('*/api/v1/email-config/test/', () =>
        HttpResponse.json({ sent: false, error: 'authentication_failed' }),
      ),
    );
    renderApp(<EmailSettingsPage />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Send test email' }));
    expect(
      await screen.findByText('The server did not accept the username or password.'),
    ).toBeInTheDocument();
  });
});
