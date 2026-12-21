import { InMemoryWebStorage, UserManager, WebStorageStateStore } from 'oidc-client-ts';
import type { UserManagerSettings } from 'oidc-client-ts';

/** Same-origin Keycloak realm (nginx serves it under /auth/). */
export function oidcSettings(origin = window.location.origin): UserManagerSettings {
  return {
    authority: import.meta.env.VITE_OIDC_AUTHORITY ?? `${origin}/auth/realms/smart-inventory`,
    client_id: import.meta.env.VITE_OIDC_CLIENT_ID ?? 'si-web',
    redirect_uri: `${origin}/signin-callback`,
    post_logout_redirect_uri: `${origin}/`,
    response_type: 'code', // Authorization Code + PKCE (S256); no implicit flow, no password grant
    scope: 'openid profile email',
    automaticSilentRenew: true, // refresh-token renewal (same origin, no iframe)
    // Tokens live in memory only. A reload signs in again silently through the Keycloak SSO cookie.
    userStore: new WebStorageStateStore({ store: new InMemoryWebStorage() }),
    // Only the short-lived PKCE state (no tokens) must survive the redirect to Keycloak and back.
    stateStore: new WebStorageStateStore({ store: window.sessionStorage }),
    loadUserInfo: false,
  };
}

let manager: UserManager | null = null;

export function getUserManager(): UserManager {
  manager ??= new UserManager(oidcSettings());
  return manager;
}

/** Test hook. */
export function resetUserManager(): void {
  manager?.stopSilentRenew();
  manager = null;
}
