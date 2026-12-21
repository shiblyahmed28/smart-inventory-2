import type { User } from 'oidc-client-ts';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import type { ReactNode } from 'react';
import { setTokenProvider, setUnauthorizedHandler } from '@/api/client';
import { getUserManager } from './oidc';

export type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated' | 'signing-out' | 'error';

interface AuthContextValue {
  status: AuthStatus;
  user: User | null;
  signIn: (returnTo?: string) => Promise<void>;
  signOut: () => Promise<void>;
  completeSignIn: () => Promise<string>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const REJECTED_KEY = 'si-token-rejected-at';
// A second rejection this soon after signing in again is not an ended session; redirecting again would loop.
const REJECTED_LOOP_MS = 15_000;

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [user, setUser] = useState<User | null>(null);
  const userRef = useRef<User | null>(null);

  const signingOut = useRef(false);

  const apply = useCallback((next: User | null) => {
    if (signingOut.current) return; // leaving through Keycloak: do not let the guard start a new sign-in meanwhile
    userRef.current = next;
    setUser(next);
    setStatus(next && !next.expired ? 'authenticated' : 'unauthenticated');
  }, []);

  useEffect(() => {
    const manager = getUserManager();
    setTokenProvider(() => userRef.current?.access_token ?? null);
    setUnauthorizedHandler(() => {
      if (!userRef.current || signingOut.current) return;
      const last = Number(window.sessionStorage.getItem(REJECTED_KEY) ?? 0);
      window.sessionStorage.setItem(REJECTED_KEY, String(Date.now()));
      userRef.current = null;
      if (Date.now() - last < REJECTED_LOOP_MS) {
        setUser(null);
        setStatus('error');
        return;
      }
      apply(null);
      void manager.removeUser();
    });
    const onLoaded = (u: User) => apply(u);
    const onUnloaded = () => apply(null);
    manager.events.addUserLoaded(onLoaded);
    manager.events.addUserUnloaded(onUnloaded);
    manager.events.addAccessTokenExpired(onUnloaded);
    manager.events.addSilentRenewError(onUnloaded);
    // Tokens are in memory only, so after a reload there is no user until the sign-in redirect completes.
    manager
      .getUser()
      .then(apply)
      .catch(() => setStatus('error'));
    return () => {
      manager.events.removeUserLoaded(onLoaded);
      manager.events.removeUserUnloaded(onUnloaded);
      manager.events.removeAccessTokenExpired(onUnloaded);
      manager.events.removeSilentRenewError(onUnloaded);
    };
  }, [apply]);

  const signIn = useCallback(async (returnTo = '/') => {
    await getUserManager().signinRedirect({ state: { returnTo } });
  }, []);

  const signOut = useCallback(async () => {
    const manager = getUserManager();
    const idToken = userRef.current?.id_token;
    signingOut.current = true;
    setStatus('signing-out');
    try {
      await manager.signoutRedirect(idToken ? { id_token_hint: idToken } : {});
    } catch {
      signingOut.current = false;
      setStatus('error');
    }
  }, []);

  const completeSignIn = useCallback(async () => {
    const signedIn = await getUserManager().signinCallback();
    apply(signedIn ?? null);
    const state = signedIn?.state as { returnTo?: string } | undefined;
    const target = state?.returnTo;
    // Same-site paths only: `//host` would be read by the browser as another origin.
    return target && target.startsWith('/') && !target.startsWith('//') ? target : '/';
  }, [apply]);

  const value = useMemo(
    () => ({ status, user, signIn, signOut, completeSignIn }),
    [status, user, signIn, signOut, completeSignIn],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
