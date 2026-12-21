import { http, HttpResponse } from 'msw';
import { server } from '@/test/server';
import i18n from '@/i18n';
import { apiFetch, setOrganizationProvider, setTokenProvider } from './client';
import { ApiError, errorText } from './errors';
import { newIdempotencyKey, useIdempotencyKey } from './idempotency';
import { renderHook } from '@testing-library/react';

afterEach(() => {
  setTokenProvider(() => null);
  setOrganizationProvider(() => null);
});

describe('apiFetch', () => {
  it('sends bearer token, language, organization and idempotency headers', async () => {
    let seen: Headers | null = null;
    server.use(
      http.post('*/api/v1/things/', ({ request }) => {
        seen = request.headers;
        return HttpResponse.json({ ok: true }, { status: 201 });
      }),
    );
    setTokenProvider(() => 'tok-123');
    setOrganizationProvider(() => 'org-1');
    await i18n.changeLanguage('bn');
    await apiFetch('/api/v1/things/', { method: 'POST', body: { a: 1 }, idempotencyKey: 'key-1' });
    const h = seen as unknown as Headers;
    expect(h.get('authorization')).toBe('Bearer tok-123');
    expect(h.get('accept-language')).toBe('bn');
    expect(h.get('x-organization-id')).toBe('org-1');
    expect(h.get('idempotency-key')).toBe('key-1');
    expect(h.get('content-type')).toBe('application/json');
  });

  it('sends no Authorization or organization header when there is none', async () => {
    let seen: Headers | null = null;
    server.use(
      http.get('*/api/v1/x/', ({ request }) => {
        seen = request.headers;
        return HttpResponse.json({});
      }),
    );
    await apiFetch('/api/v1/x/');
    const h = seen as unknown as Headers;
    expect(h.get('authorization')).toBeNull();
    expect(h.get('x-organization-id')).toBeNull();
  });

  it('parses the error envelope into an ApiError with both languages', async () => {
    server.use(
      http.get('*/api/v1/stock/', () =>
        HttpResponse.json(
          {
            error: {
              code: 'insufficient_stock',
              message: 'Only 4 PCS',
              message_en: 'Only 4 PCS',
              message_bn: 'মাত্র ৪ পিস',
              details: [{ field: 'lines[0].qty', code: 'max_value', message: 'too big' }],
              request_id: 'rid-9',
            },
          },
          { status: 422 },
        ),
      ),
    );
    const error = await apiFetch('/api/v1/stock/').catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    const api = error as ApiError;
    expect([api.status, api.code, api.requestId]).toEqual([422, 'insufficient_stock', 'rid-9']);
    expect(api.details[0]?.field).toBe('lines[0].qty');
    await i18n.changeLanguage('bn');
    expect(errorText(api)).toBe('মাত্র ৪ পিস');
    await i18n.changeLanguage('en');
    expect(errorText(api)).toBe('Only 4 PCS');
  });

  it('turns a non-envelope failure into a translated unknown error', async () => {
    server.use(
      http.get('*/api/v1/y/', () => new HttpResponse('<html>bad gateway</html>', { status: 502 })),
    );
    const error = (await apiFetch('/api/v1/y/').catch((e: unknown) => e)) as ApiError;
    expect(error.status).toBe(502);
    expect(error.code).toBe('unknown');
  });

  it('reports a network failure as code "network"', async () => {
    server.use(http.get('*/api/v1/z/', () => HttpResponse.error()));
    const error = (await apiFetch('/api/v1/z/').catch((e: unknown) => e)) as ApiError;
    expect(error.code).toBe('network');
    expect(errorText(error)).toBe(i18n.t('errors:network'));
  });
});

describe('idempotency key', () => {
  it('creates UUIDs', () => {
    expect(newIdempotencyKey()).toMatch(/^[0-9a-f-]{36}$/);
  });

  it('is reused on retry and renewed after success', () => {
    const { result } = renderHook(() => useIdempotencyKey());
    const first = result.current.key();
    expect(result.current.key()).toBe(first); // retry of the same submission
    result.current.renew();
    expect(result.current.key()).not.toBe(first); // next submission
  });
});
