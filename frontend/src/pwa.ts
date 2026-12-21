/** The service worker is for built releases only: in development it would hand out stale files. */
export function registerServiceWorker(): void {
  if (!import.meta.env.PROD || !('serviceWorker' in navigator)) return;
  window.addEventListener('load', () => {
    // without one the app works the same, only without the stored shell (an untrusted certificate refuses it)
    navigator.serviceWorker.register('/sw.js').catch(() => undefined);
  });
}
