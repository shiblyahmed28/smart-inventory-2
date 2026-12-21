import { useEffect, useState } from 'react';

/** `value`, but only after it has stopped changing for `delay` ms (search boxes that call the server). */
export function useDebounced<T>(value: T, delay = 250): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}
