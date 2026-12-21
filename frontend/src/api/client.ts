import { canonicalSearch } from '@/i18n/digits';
import i18n from '@/i18n';
import { ApiError, networkError, parseErrorResponse } from './errors';

type TokenProvider = () => string | null;
type OrganizationProvider = () => string | null;

let tokenProvider: TokenProvider = () => null;
// Set by the AuthProvider: the API no longer accepts our token (the session was ended elsewhere).
let unauthorizedHandler: () => void = () => undefined;
// Set by api/organization.ts (the organization switcher); without it the server uses the default membership.
let organizationProvider: OrganizationProvider = () => null;

export function setTokenProvider(provider: TokenProvider): void {
  tokenProvider = provider;
}
export function setUnauthorizedHandler(handler: () => void): void {
  unauthorizedHandler = handler;
}
export function setOrganizationProvider(provider: OrganizationProvider): void {
  organizationProvider = provider;
}

const API_BASE = import.meta.env.VITE_API_BASE ?? '';

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  query?: Record<string, string | number | boolean | string[] | undefined>;
  /** Required by docs/API.md for POSTs that post stock, approve, issue, receive or create documents. */
  idempotencyKey?: string;
  ifMatch?: string;
  signal?: AbortSignal;
}

export function buildHeaders(options: RequestOptions): Headers {
  const headers = new Headers({ Accept: 'application/json', 'Accept-Language': i18n.language });
  const token = tokenProvider();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const organization = organizationProvider();
  if (organization) headers.set('X-Organization-Id', organization);
  if (options.idempotencyKey) headers.set('Idempotency-Key', options.idempotencyKey);
  if (options.ifMatch) headers.set('If-Match', options.ifMatch);
  if (options.body !== undefined) headers.set('Content-Type', 'application/json');
  return headers;
}

async function readJson(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

/** The single HTTP entry point of the app (AGENTS.md: all frontend HTTP calls go through src/api/). */
export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const url = new URL(`${API_BASE}${path}`, window.location.origin);
  for (const [k, v] of Object.entries(options.query ?? {})) {
    if (Array.isArray(v)) v.forEach((one) => url.searchParams.append(k, one));
    else if (v !== undefined)
      url.searchParams.set(k, k === 'search' ? canonicalSearch(String(v)) : String(v));
  }
  let response: Response;
  try {
    response = await fetch(url, {
      method: options.method ?? 'GET',
      headers: buildHeaders(options),
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw networkError();
  }
  return finish<T>(response);
}

async function finish<T>(response: Response): Promise<T> {
  const payload = await readJson(response);
  if (!response.ok) {
    if (response.status === 401 && tokenProvider()) unauthorizedHandler();
    throw parseErrorResponse(response.status, payload);
  }
  return payload as T;
}

/** A binary answer (GET unless told otherwise) with the bearer token (e.g. the organization logo); null when the server answers 204. */
export async function apiBlob(path: string, options: RequestOptions = {}): Promise<Blob | null> {
  let response: Response;
  try {
    response = await fetch(new URL(`${API_BASE}${path}`, window.location.origin), {
      method: options.method ?? 'GET',
      headers: buildHeaders(options),
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch {
    throw networkError();
  }
  if (!response.ok) return finish<null>(response);
  return response.status === 204 ? null : response.blob();
}

/** A POST that answers with a file, or with JSON when the file will come later (report exports). */
export async function apiFileOrJson<T>(
  path: string,
  body: unknown,
): Promise<{ file: Blob; name: string } | { json: T }> {
  let response: Response;
  try {
    response = await fetch(new URL(`${API_BASE}${path}`, window.location.origin), {
      method: 'POST',
      headers: buildHeaders({ body }),
      body: JSON.stringify(body),
    });
  } catch {
    throw networkError();
  }
  const disposition = response.headers.get('Content-Disposition');
  if (!response.ok || !disposition) return { json: await finish<T>(response) };
  const name = /filename="([^"]+)"/.exec(disposition)?.[1] ?? 'download';
  return { file: await response.blob(), name };
}

/** A `multipart/form-data` POST (file uploads); the browser sets the content type with its boundary. */
export async function apiUpload<T>(
  path: string,
  form: FormData,
  options: { idempotencyKey?: string } = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(new URL(`${API_BASE}${path}`, window.location.origin), {
      method: 'POST',
      headers: buildHeaders({ idempotencyKey: options.idempotencyKey }),
      body: form,
    });
  } catch {
    throw networkError();
  }
  return finish<T>(response);
}

export { ApiError };
