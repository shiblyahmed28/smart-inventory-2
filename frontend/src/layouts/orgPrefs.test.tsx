import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { HttpResponse, http } from 'msw';
import { Route, Routes } from 'react-router';
import {
  getActiveOrganizationId,
  resetActiveOrganization,
  setActiveOrganizationId,
} from '@/api/organization';
import { useOrgUnitTree } from '@/api/organizations';
import { renderApp } from '@/test/render';
import { server } from '@/test/server';
import { meFixture, perm, serveMe } from '@/test/fixtures';
import { PREF, readPref, writePref } from '@/prefs/storage';
import { AppShell } from './AppShell';

vi.mock('@/auth/AuthProvider', () => ({
  useAuth: () => ({ signOut: vi.fn(), user: { profile: { name: 'X' } }, status: 'authenticated' }),
}));

afterEach(() => {
  setActiveOrganizationId(null);
  resetActiveOrganization();
});

function Units() {
  const tree = useOrgUnitTree(false);
  return <p>{tree.data?.map((n) => n.name_en).join(',') ?? 'loading'}</p>;
}

function shell() {
  return renderApp(
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Units />} />
      </Route>
    </Routes>,
  );
}

describe('organization switcher', () => {
  it('lists the memberships, sends X-Organization-Id and shows the other organization’s data', async () => {
    const sent: (string | null)[] = [];
    serveMe(meFixture());
    server.use(
      http.get('*/api/v1/org-units/tree/', ({ request }) => {
        const org = request.headers.get('X-Organization-Id');
        sent.push(org);
        return HttpResponse.json([
          {
            id: 'u',
            code: 'U',
            name_en: org === 'org-b' ? 'Beta HQ' : 'Alpha HQ',
            name_bn: '',
            type: 'HQ',
            is_active: true,
            children: [],
          },
        ]);
      }),
    );
    const user = userEvent.setup();
    shell();
    expect(await screen.findByText('Alpha HQ')).toBeInTheDocument();
    await user.click(await screen.findByTestId('org-switcher'));
    await user.click(await screen.findByText('Beta Ltd (ORG-B)'));
    expect(await screen.findByText('Beta HQ')).toBeInTheDocument();
    expect(getActiveOrganizationId()).toBe('org-b');
    expect(readPref(PREF.organization)).toBe('org-b'); // remembered for the next visit
    expect(sent).toContain('org-b');
  });

  it('forgets a remembered organization the user no longer belongs to', async () => {
    setActiveOrganizationId('org-gone');
    serveMe(meFixture());
    server.use(http.get('*/api/v1/org-units/tree/', () => HttpResponse.json([])));
    shell();
    await waitFor(() => expect(getActiveOrganizationId()).toBeNull());
  });
});

describe('menu gating (convenience only)', () => {
  it('shows admin links only for the permissions the user holds', async () => {
    serveMe(meFixture({ permissions: [perm('rbac.role.view'), perm('users.user.view')] }));
    server.use(http.get('*/api/v1/org-units/tree/', () => HttpResponse.json([])));
    shell();
    const nav = await screen.findByRole('complementary', { name: /main navigation/i });
    await waitFor(() =>
      expect(within(nav).getByRole('link', { name: 'Roles' })).toBeInTheDocument(),
    );
    expect(within(nav).getByRole('link', { name: 'Users' })).toBeInTheDocument();
    expect(within(nav).queryByRole('link', { name: 'Employees' })).not.toBeInTheDocument();
  });
});

describe('preferences follow the user', () => {
  it('first sign-in on a browser sends the browser’s theme, language and colour to the server', async () => {
    writePref(PREF.theme, 'green');
    writePref(PREF.language, 'bn');
    const saved: object[] = [];
    const me = meFixture();
    server.use(
      http.get('*/api/v1/me/', () => HttpResponse.json(me)),
      http.patch('*/api/v1/me/preferences/', async ({ request }) => {
        const body = (await request.json()) as object;
        saved.push(body);
        return HttpResponse.json({ ...me.preferences, ...body });
      }),
      http.get('*/api/v1/org-units/tree/', () => HttpResponse.json([])),
    );
    shell();
    await waitFor(() => expect(saved.length).toBeGreaterThan(0));
    expect(saved[0]).toMatchObject({ theme: 'green', language: 'bn' });
  });

  it('on another browser the server’s preferences win', async () => {
    window.localStorage.clear();
    writePref(`${PREF.synced}:u1`, '1'); // this browser has signed this user in before
    writePref(PREF.theme, 'classic');
    serveMe(
      meFixture({
        preferences: {
          ...meFixture().preferences,
          theme: 'dark',
          language: 'bn',
          primary_color: '#2E7D32',
        },
      }),
    );
    server.use(http.get('*/api/v1/org-units/tree/', () => HttpResponse.json([])));
    shell();
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe('dark'));
    await waitFor(() => expect(document.documentElement.lang).toBe('bn'));
  });

  // BUG-002: a brand-new browser (nothing stored) signing in for the first time kept the default theme.
  it('a brand-new browser with nothing stored adopts the server’s preferences on first sign-in', async () => {
    window.localStorage.clear();
    serveMe(
      meFixture({ preferences: { ...meFixture().preferences, theme: 'green', language: 'bn' } }),
    );
    server.use(http.get('*/api/v1/org-units/tree/', () => HttpResponse.json([])));
    shell();
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe('green'));
    await waitFor(() => expect(document.documentElement.lang).toBe('bn'));
  });

  it('saves a theme change made in this browser', async () => {
    const saved: object[] = [];
    const me = meFixture();
    writePref(`${PREF.synced}:u1`, '1');
    server.use(
      http.get('*/api/v1/me/', () => HttpResponse.json(me)),
      http.patch('*/api/v1/me/preferences/', async ({ request }) => {
        const body = (await request.json()) as object;
        saved.push(body);
        return HttpResponse.json({ ...me.preferences, ...body });
      }),
      http.get('*/api/v1/org-units/tree/', () => HttpResponse.json([])),
    );
    shell();
    await screen.findByText('Alice Akter');
    await userEvent.click(screen.getByRole('button', { name: 'Green' }));
    await waitFor(() => expect(saved).toContainEqual({ theme: 'green' }));
  });
});
