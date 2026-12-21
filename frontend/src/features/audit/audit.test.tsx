import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { apiFetch, setTokenProvider, setUnauthorizedHandler } from '@/api/client';
import { AttachmentList } from '@/components/AttachmentList';
import { AuditTrail } from '@/components/AuditTrail';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { meFixture, perm, serveMe } from '@/test/fixtures';
import AuditLogPage from './AuditLogPage';
import LoginHistoryPage from './LoginHistoryPage';
import MyLoginsPage from './MyLoginsPage';
import MySessionsPage from './MySessionsPage';

const entry = (id: string, over = {}) => ({
  id,
  actor: 'u1',
  actor_type: 'USER',
  action: 'accounts.user.updated',
  object_type: 'accounts.user',
  object_id: 'u2',
  object_repr: 'abul',
  changes: { before: { designation: 'Keeper' }, after: { designation: 'Officer' } },
  ip: '10.0.0.1',
  at: '2026-12-18T05:00:00Z',
  ...over,
});

describe('AuditLogPage', () => {
  it('shows each entry with its before and after values', async () => {
    server.use(
      http.get('*/api/v1/audit-logs/', () =>
        HttpResponse.json({ next: null, results: [entry('a1')] }),
      ),
    );
    renderApp(<AuditLogPage />);
    expect(await screen.findByText('accounts.user.updated')).toBeInTheDocument();
    expect(screen.getByText('Keeper').tagName).toBe('DEL');
    expect(screen.getByText('Officer').tagName).toBe('INS');
  });

  it('sends the action filter to the server', async () => {
    const actions: (string | null)[] = [];
    server.use(
      http.get('*/api/v1/audit-logs/', ({ request }) => {
        actions.push(new URL(request.url).searchParams.get('action'));
        return HttpResponse.json({ next: null, results: [] });
      }),
    );
    renderApp(<AuditLogPage />);
    expect(await screen.findByText('No entries')).toBeInTheDocument();
    await userEvent.setup().type(screen.getByRole('searchbox'), 'rbac.role.updated{Enter}');
    await waitFor(() => expect(actions).toContain('rbac.role.updated'));
  });

  it('loads the next page with the cursor from the server', async () => {
    server.use(
      http.get('*/api/v1/audit-logs/', ({ request }) =>
        HttpResponse.json(
          new URL(request.url).searchParams.get('cursor') === 'abc'
            ? { next: null, results: [entry('a2', { action: 'rbac.role.created' })] }
            : { next: 'http://testserver/api/v1/audit-logs/?cursor=abc', results: [entry('a1')] },
        ),
      ),
    );
    renderApp(<AuditLogPage />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Load more' }));
    expect(await screen.findByText('rbac.role.created')).toBeInTheDocument();
  });

  it('shows an error state', async () => {
    server.use(http.get('*/api/v1/audit-logs/', () => new HttpResponse(null, { status: 500 })));
    renderApp(<AuditLogPage />);
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });
});

describe('LoginHistoryPage', () => {
  it('names the event and the device', async () => {
    server.use(
      http.get('*/api/v1/login-events/', () =>
        HttpResponse.json({
          next: null,
          results: [
            {
              id: 'e1',
              user: 'u2',
              username_attempted: 'abul',
              event_type: 'LOGIN_ERROR',
              ip: '10.0.0.9',
              browser: 'Firefox',
              os: 'Linux',
              device: 'desktop',
              geo_country: null,
              geo_city: null,
              at: '2026-12-18T05:00:00Z',
            },
          ],
        }),
      ),
    );
    renderApp(<LoginHistoryPage />);
    expect(await screen.findByText('Failed attempt')).toBeInTheDocument();
    expect(screen.getByText('Firefox · Linux · desktop')).toBeInTheDocument();
  });
});

describe('MyLoginsPage', () => {
  it('reads my own history from the own-history endpoint and filters it by event', async () => {
    const asked: (string | null)[] = [];
    server.use(
      http.get('*/api/v1/me/login-events/', ({ request }) => {
        asked.push(new URL(request.url).searchParams.get('event_type'));
        return HttpResponse.json({
          next: null,
          results: [
            {
              id: 'e1',
              user: 'u1',
              username_attempted: 'alice',
              event_type: 'LOGIN',
              ip: '10.0.0.2',
              browser: 'Chrome',
              os: 'Linux',
              device: 'desktop',
              geo_country: 'BD',
              geo_city: 'Dhaka',
              at: '2026-12-18T05:00:00Z',
            },
          ],
        });
      }),
    );
    renderApp(<MyLoginsPage />);
    expect(await screen.findByText('Signed in')).toBeInTheDocument();
    expect(screen.getByText('Dhaka, BD')).toBeInTheDocument();
    expect(screen.queryByText('alice')).not.toBeInTheDocument(); // my own history needs no user column
    expect(asked[0]).toBeNull();
  });

  it('shows the empty state', async () => {
    server.use(
      http.get('*/api/v1/me/login-events/', () => HttpResponse.json({ next: null, results: [] })),
    );
    renderApp(<MyLoginsPage />);
    expect(await screen.findByText('No sign-ins recorded')).toBeInTheDocument();
  });
});

describe('MySessionsPage', () => {
  it('ends one of my sessions through the own-session endpoint', async () => {
    let ended = false;
    server.use(
      http.get('*/api/v1/me/sessions/', () =>
        HttpResponse.json({
          next: null,
          results: [
            {
              id: 's1',
              user: 'u1',
              username: 'alice',
              started_at: '2026-12-18T04:00:00Z',
              last_seen_at: '2026-12-18T05:00:00Z',
              ip: '10.0.0.7',
              user_agent: 'Firefox',
            },
          ],
        }),
      ),
      http.post('*/api/v1/me/sessions/s1/end/', () => {
        ended = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    renderApp(<MySessionsPage />);
    const u = userEvent.setup();
    await u.click(await screen.findByRole('button', { name: 'End session' }));
    const dialog = await screen.findByRole('dialog');
    await u.type(within(dialog).getByRole('textbox'), 'alice');
    await u.click(within(dialog).getByRole('button', { name: 'End session' }));
    await waitFor(() => expect(ended).toBe(true));
  });
});

describe('AuditTrail', () => {
  it('asks only for the history of its record', async () => {
    serveMe(meFixture({ permissions: [perm('audit.log.view')] }));
    let asked = '';
    server.use(
      http.get('*/api/v1/audit-logs/', ({ request }) => {
        asked = new URL(request.url).search;
        return HttpResponse.json({ next: null, results: [entry('a1')] });
      }),
    );
    renderApp(<AuditTrail objectType="accounts.user" objectId="u2" />);
    expect(await screen.findByText('accounts.user.updated')).toBeInTheDocument();
    expect(asked).toBe('?object_type=accounts.user&object_id=u2');
  });

  it('renders nothing without the permission', async () => {
    serveMe(meFixture());
    renderApp(<AuditTrail objectType="accounts.user" objectId="u2" />);
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText('History')).not.toBeInTheDocument();
  });
});

describe('AttachmentList', () => {
  const list = http.get('*/api/v1/attachments/', () =>
    HttpResponse.json({
      count: 1,
      next: null,
      previous: null,
      results: [
        {
          id: 'f1',
          original_name: 'challan.pdf',
          content_type: 'application/pdf',
          size: 2048,
          created_at: '2026-12-18T05:00:00Z',
        },
      ],
    }),
  );

  it('lists the files and offers no upload without the upload permission', async () => {
    serveMe(meFixture({ permissions: [perm('files.attachment.view')] }));
    server.use(list);
    renderApp(<AttachmentList ownerType="organizations.orgunit" ownerId="unit1" />);
    expect(await screen.findByText('challan.pdf')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Attach a file' })).not.toBeInTheDocument();
  });

  it('shows why the server refused an upload', async () => {
    serveMe(
      meFixture({
        permissions: ['files.attachment.view', 'files.attachment.upload'].map((c) => perm(c)),
      }),
    );
    server.use(list);
    // jsdom cannot send a multipart body through MSW, so the POST alone is answered at fetch
    const realFetch = window.fetch.bind(window);
    const spy = vi.spyOn(window, 'fetch').mockImplementation((input, init) =>
      init?.method === 'POST'
        ? Promise.resolve(
            Response.json(
              {
                error: {
                  code: 'validation_error',
                  message: 'This type of file is not allowed.',
                  details: [
                    {
                      field: 'file',
                      code: 'type_not_allowed',
                      message: 'This type of file is not allowed.',
                    },
                  ],
                },
              },
              { status: 400 },
            ),
          )
        : realFetch(input, init),
    );
    try {
      renderApp(<AttachmentList ownerType="organizations.orgunit" ownerId="unit1" />);
      await screen.findByRole('button', { name: 'Attach a file' });
      await userEvent
        .setup({ applyAccept: false })
        .upload(screen.getByTestId('attachment-input'), new File(['x'], 'run.exe'));
      expect(await screen.findByText('This type of file is not allowed.')).toBeInTheDocument();
      const post = spy.mock.calls.find(([, init]) => init?.method === 'POST');
      const form = post?.[1]?.body as FormData;
      expect(form.get('owner_type')).toBe('organizations.orgunit');
      expect(form.get('owner_id')).toBe('unit1');
    } finally {
      spy.mockRestore();
    }
  });
});

describe('a rejected token', () => {
  afterEach(() => {
    setTokenProvider(() => null);
    setUnauthorizedHandler(() => undefined);
  });

  it('is reported once the API answers 401 to a signed-in caller', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    setTokenProvider(() => 'token');
    server.use(http.get('*/api/v1/me/', () => new HttpResponse(null, { status: 401 })));
    await expect(apiFetch('/api/v1/me/')).rejects.toMatchObject({ status: 401 });
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it('is not reported for a 403', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    setTokenProvider(() => 'token');
    server.use(http.get('*/api/v1/me/', () => new HttpResponse(null, { status: 403 })));
    await expect(apiFetch('/api/v1/me/')).rejects.toMatchObject({ status: 403 });
    expect(handler).not.toHaveBeenCalled();
  });
});
