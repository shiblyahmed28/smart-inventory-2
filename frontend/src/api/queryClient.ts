import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query';
import { ApiError } from './errors';

type Notifier = (error: unknown) => void;
let notifier: Notifier = () => undefined;

/** The shell registers an antd notification here, so any failed query or mutation shows one message. */
export function setErrorNotifier(fn: Notifier): void {
  notifier = fn;
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => {
        // Queries can opt out of the global toast (their page shows its own error state).
        if (query.meta?.silent !== true) notifier(error);
      },
    }),
    mutationCache: new MutationCache({
      onError: (error, _vars, _ctx, mutation) => {
        if (mutation.meta?.silent !== true) notifier(error);
      },
    }),
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        retry: (count, error) =>
          !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
      },
    },
  });
}
