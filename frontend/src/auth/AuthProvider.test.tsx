import { act, render, screen, waitFor } from '@testing-library/react';
import type { User } from 'oidc-client-ts';
import { http, HttpResponse } from 'msw';
import { apiFetch } from '@/api/client';
import { server } from '@/test/server';
import { AuthProvider, useAuth } from './AuthProvider';

// The user-visible half of "force logout": the API answers 401 to a token whose session was ended.
const manager = vi.hoisted(() => ({
  getUser: vi.fn(),
  removeUser: vi.fn(),
  signinRedirect: vi.fn(),
  signoutRedirect: vi.fn(),
  events: {
    addUserLoaded: vi.fn(),
    addUserUnloaded: vi.fn(),
    addAccessTokenExpired: vi.fn(),
    addSilentRenewError: vi.fn(),
    removeUserLoaded: vi.fn(),
    removeUserUnloaded: vi.fn(),
    removeAccessTokenExpired: vi.fn(),
    removeSilentRenewError: vi.fn(),
  },
}));
vi.mock('./oidc', () => ({ getUserManager: () => manager }));

const signedIn = { access_token: 'token', id_token: 'id', expired: false } as unknown as User;

function Status() {
  const { status, signOut } = useAuth();
  return (
    <>
      <p data-testid="status">{status}</p>
      <button onClick={() => void signOut()}>out</button>
    </>
  );
}

async function renderSignedIn() {
  manager.getUser.mockResolvedValue(signedIn);
  render(
    <AuthProvider>
      <Status />
    </AuthProvider>,
  );
  await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('authenticated'));
}

const rejected = () => apiFetch('/api/v1/me/').catch(() => undefined);

describe('AuthProvider and a token the API rejects', () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    manager.removeUser.mockResolvedValue(undefined);
    server.use(http.get('*/api/v1/me/', () => new HttpResponse(null, { status: 401 })));
  });
  afterEach(() => vi.clearAllMocks());

  it('drops the token and goes back to signed out, so the guard starts a new sign-in', async () => {
    await renderSignedIn();
    await act(rejected);
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('unauthenticated'));
    expect(manager.removeUser).toHaveBeenCalledTimes(1);
  });

  it('shows the error state when the new token is rejected straight away, instead of looping', async () => {
    window.sessionStorage.setItem('si-token-rejected-at', String(Date.now() - 2_000));
    await renderSignedIn();
    await act(rejected);
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('error'));
    expect(manager.removeUser).not.toHaveBeenCalled();
  });

  it('sends a rejection older than the loop window back to signing in', async () => {
    window.sessionStorage.setItem('si-token-rejected-at', String(Date.now() - 60_000));
    await renderSignedIn();
    await act(rejected);
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('unauthenticated'));
  });

  it('ignores a 401 while the person is signing out', async () => {
    manager.signoutRedirect.mockReturnValue(new Promise(() => undefined)); // the browser is leaving
    await renderSignedIn();
    await act(async () => {
      screen.getByRole('button', { name: 'out' }).click();
    });
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('signing-out'));
    await act(rejected);
    expect(screen.getByTestId('status')).toHaveTextContent('signing-out');
    expect(manager.removeUser).not.toHaveBeenCalled();
  });

  it('does nothing for a 401 when no token was ever held', async () => {
    manager.getUser.mockResolvedValue(null);
    render(
      <AuthProvider>
        <Status />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByTestId('status')).toHaveTextContent('unauthenticated'));
    await act(rejected);
    expect(screen.getByTestId('status')).toHaveTextContent('unauthenticated');
    expect(manager.removeUser).not.toHaveBeenCalled();
  });
});
