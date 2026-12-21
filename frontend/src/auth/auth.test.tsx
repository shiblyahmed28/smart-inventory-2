import { screen } from '@testing-library/react';
import type { renderApp as renderAppType } from '@/test/render';
import type { RequireAuth as RequireAuthType } from './RequireAuth';
import { InMemoryWebStorage } from 'oidc-client-ts';
import { oidcSettings } from './oidc';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import type { Me, MePermission } from '../api/me';
import { can, useCan } from './useCan';
import { renderHook } from '@testing-library/react';

describe('OIDC configuration', () => {
  const settings = oidcSettings('https://inventory.example.test');

  it('uses Authorization Code + PKCE against our own realm, same origin', () => {
    expect(settings.response_type).toBe('code');
    expect(settings.client_id).toBe('si-web');
    expect(settings.authority).toBe('https://inventory.example.test/auth/realms/smart-inventory');
    expect(settings.redirect_uri).toBe('https://inventory.example.test/signin-callback');
    expect(settings.scope).toContain('openid');
  });

  it('keeps tokens in memory only: the user store is not localStorage or sessionStorage', () => {
    const store = settings.userStore as unknown as { _store: unknown };
    expect(store._store).toBeInstanceOf(InMemoryWebStorage);
    expect(store._store).not.toBe(window.localStorage);
    expect(store._store).not.toBe(window.sessionStorage);
  });

  it('renews silently', () => {
    expect(settings.automaticSilentRenew).toBe(true);
  });
});

describe('can / useCan', () => {
  const perm = (code: string, over: Partial<MePermission> = {}): MePermission => ({
    code,
    name_en: code,
    name_bn: code,
    is_sensitive: false,
    everything: false,
    org_unit_ids: [],
    warehouse_ids: [],
    ...over,
  });
  const me = (over: Partial<Me> = {}): Me => ({
    id: 'u1',
    username: 'abul',
    email: '',
    display_name: 'Abul',
    is_active: true,
    is_super_admin: false,
    last_login_at: null,
    profile: { designation: '', phone: '', photo_path: '', org_unit: null },
    preferences: {
      language: 'en',
      theme: 'classic',
      primary_color: '',
      background_color: '',
      text_color: '',
      density: 'comfortable',
      saved_filters: {},
      dashboard_layout_id: '',
    },
    organizations: [],
    permissions: [],
    permissions_organization: 'o1',
    ...over,
  });

  it('permits nothing without a user or without the permission', () => {
    expect(can(undefined, 'users.user.view')).toBe(false);
    expect(can(me(), 'users.user.view')).toBe(false);
  });

  it('honours the scope of a permission', () => {
    const user = me({
      permissions: [
        perm('users.user.view', { everything: true }),
        perm('users.employee.view', { org_unit_ids: ['unit-a'], warehouse_ids: ['wh-a'] }),
      ],
    });
    expect(can(user, 'users.user.view')).toBe(true);
    expect(can(user, 'users.user.view', 'anything')).toBe(true);
    expect(can(user, 'users.employee.view')).toBe(true);
    expect(can(user, 'users.employee.view', 'wh-a')).toBe(true);
    expect(can(user, 'users.employee.view', 'unit-a')).toBe(true);
    expect(can(user, 'users.employee.view', 'wh-b')).toBe(false);
  });

  it('a super admin can do everything', () => {
    expect(can(me({ is_super_admin: true }), 'anything.at.all', 'x')).toBe(true);
  });

  it('useCan reads the permissions from the cached /me/ record', () => {
    const client = new QueryClient();
    client.setQueryData(
      ['me', null],
      me({ permissions: [perm('rbac.role.view', { everything: true })] }),
    );
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useCan(), { wrapper });
    expect(result.current('rbac.role.view')).toBe(true);
    expect(result.current('rbac.role.edit')).toBe(false);
  });
});

describe('RequireAuth', () => {
  const signIn = vi.fn();
  let status = '';
  let RequireAuth: typeof RequireAuthType;
  let renderApp: typeof renderAppType;

  // importing the app takes seconds on a busy machine: it happens here, not inside a test's time
  beforeAll(async () => {
    vi.resetModules();
    vi.doMock('./AuthProvider', () => ({ useAuth: () => ({ status, signIn }) }));
    ({ RequireAuth } = await import('./RequireAuth'));
    ({ renderApp } = await import('@/test/render'));
  }, 90_000);
  afterEach(() => signIn.mockClear());

  function renderGuard(as: string) {
    status = as;
    renderApp(
      <RequireAuth>
        <p>secret page</p>
      </RequireAuth>,
    );
  }

  it('sends a signed-out visitor to Keycloak', () => {
    renderGuard('unauthenticated');
    expect(signIn).toHaveBeenCalledWith('/');
  });

  it('does not start a new sign-in while the user is signing out', () => {
    renderGuard('signing-out');
    expect(signIn).not.toHaveBeenCalled();
    expect(screen.queryByText('secret page')).not.toBeInTheDocument();
  });

  it('shows the page only when authenticated', () => {
    renderGuard('authenticated');
    expect(screen.getByText('secret page')).toBeInTheDocument();
  });
});
