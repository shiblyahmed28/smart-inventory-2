// The app shell for the scan screens (7.4): the page and its built files open again on a weak network. Nothing from
// the API or the identity provider is ever kept, so there is no offline posting. FUTURE(backlog): an offline scan queue.
const CACHE = 'si-shell-v1';
const KEEP = 120; // built files of old releases drop out, oldest first

async function store(cache, request, response) {
  await cache.put(request, response);
  const keys = (await cache.keys()).filter((k) => !k.url.endsWith('/index.html'));
  await Promise.all(keys.slice(0, Math.max(0, keys.length - KEEP)).map((k) => cache.delete(k)));
}

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add('/index.html')));
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;

  if (request.mode === 'navigate') {
    if (!url.pathname.startsWith('/scan/')) return;
    // network first, so a new release is taken as soon as it is reachable
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone();
          if (response.ok) caches.open(CACHE).then((cache) => cache.put('/index.html', copy));
          return response;
        })
        .catch(() => caches.match('/index.html')),
    );
    return;
  }

  // built files carry their content's hash in the name: once stored they never change
  if (url.pathname.startsWith('/assets/') || url.pathname.startsWith('/fonts/')) {
    event.respondWith(
      caches.match(request).then(
        (stored) =>
          stored ??
          fetch(request).then((response) => {
            const copy = response.clone();
            if (response.ok) caches.open(CACHE).then((cache) => store(cache, request, copy));
            return response;
          }),
      ),
    );
  }
});
