'use strict';

const CACHE_NAME = '%%CACHE_PREFIX%%%%VERSION%%';
const APP_BASE = self.registration.scope;
const INDEX_URL = new URL('index.html', APP_BASE).href;
const ROOT_URL = APP_BASE;
const ASSETS = [
  new URL('manifest.webmanifest', APP_BASE).href,
  new URL('icons/icon-192.png', APP_BASE).href,
  new URL('icons/icon-512.png', APP_BASE).href,
  new URL('icons/icon-512-maskable.png', APP_BASE).href
];

// Some hosts redirect asset requests. Re-fetch the final URL so the cache
// stores a normal response rather than an iOS-problematic redirect response.
async function fetchFinal(url, options = {}) {
  let response = await fetch(url, options);
  if (response.redirected && response.url) {
    response = await fetch(response.url, options);
  }
  return response;
}

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    const page = await fetchFinal(INDEX_URL, { cache: 'reload' });
    if (!page.ok) throw new Error(`Unable to cache app shell: ${page.status}`);
    await cache.put(INDEX_URL, page.clone());
    await cache.put(ROOT_URL, page.clone());

    // Optional assets should not prevent the app shell from installing.
    await Promise.all(ASSETS.map(async url => {
      try {
        const response = await fetchFinal(url, { cache: 'reload' });
        if (response.ok) await cache.put(url, response);
      } catch (error) {
        console.warn('Could not precache asset:', url, error);
      }
    }));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys
      .filter(key => key.startsWith('%%CACHE_PREFIX%%') && key !== CACHE_NAME)
      .map(key => caches.delete(key)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (!url.href.startsWith(APP_BASE)) return;

  // Let the browser retrieve these directly so updates to the worker and
  // manifest are not trapped behind the app's offline navigation fallback.
  if (url.pathname.endsWith('/sw.js') || url.pathname.endsWith('/manifest.webmanifest')) return;

  event.respondWith((async () => {
    const cache = await caches.open(CACHE_NAME);

    if (request.mode === 'navigate') {
      const cached = await cache.match(request, { ignoreSearch: true })
        || await cache.match(INDEX_URL)
        || await cache.match(ROOT_URL);
      if (cached) return cached;

      try {
        const response = await fetchFinal(request);
        if (response.ok) {
          await cache.put(request, response.clone());
          await cache.put(INDEX_URL, response.clone());
          await cache.put(ROOT_URL, response.clone());
        }
        return response;
      } catch (error) {
        return new Response(
          '%%APP_NAME%% is not available offline yet. Open it once while connected to the internet.',
          { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } }
        );
      }
    }

    const cached = await cache.match(request, { ignoreSearch: true });
    if (cached) return cached;

    try {
      const response = await fetchFinal(request);
      if (response.ok) await cache.put(request, response.clone());
      return response;
    } catch (error) {
      return Response.error();
    }
  })());
});
