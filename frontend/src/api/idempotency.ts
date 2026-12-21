import { useCallback, useRef } from 'react';

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

/**
 * One Idempotency-Key per form submission, reused on every retry of that submission (docs/API.md §1).
 * Call `key()` when sending; call `renew()` once the submission succeeded or the form data changed.
 */
export function useIdempotencyKey(): { key: () => string; renew: () => void } {
  const ref = useRef<string | null>(null);
  const key = useCallback(() => (ref.current ??= newIdempotencyKey()), []);
  const renew = useCallback(() => {
    ref.current = null;
  }, []);
  return { key, renew };
}
