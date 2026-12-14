/* OfferFlow service worker.
 *
 * Caches ONLY the static app shell and same-origin static assets so the app
 * installs and opens offline. It never caches API responses: the backend is
 * a separate origin (cross-origin requests are left alone entirely), and
 * same-origin /api/ paths are excluded too in case that ever changes.
 *
 * Bump CACHE_VERSION when the precache list changes; hashed /assets/ files
 * are runtime-cached cache-first, so new builds are picked up via the
 * network-first navigation fetching a fresh index.html.
 */
const CACHE_VERSION = 'v1'
const CACHE_NAME = `offerflow-static-${CACHE_VERSION}`
const CACHE_PREFIX = 'offerflow-'

const PRECACHE_URLS = [
  '/',
  '/index.html',
  '/offline.html',
  '/manifest.webmanifest',
  '/favicon.svg',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/icon-maskable-512.png',
  '/icons/apple-touch-icon.png',
]

self.addEventListener('install', (event) => {
  // No skipWaiting() here: a new worker waits so the page can offer the
  // "new version available" refresh prompt instead of swapping mid-session.
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE_URLS)))
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting()
  }
})

function isStaticAsset(url, request) {
  return (
    url.pathname.startsWith('/assets/') ||
    url.pathname.startsWith('/icons/') ||
    ['style', 'script', 'image', 'font'].includes(request.destination)
  )
}

self.addEventListener('fetch', (event) => {
  const { request } = event
  if (request.method !== 'GET' || request.headers.has('range')) return

  const url = new URL(request.url)
  // Cross-origin (including every API call to the backend): network only,
  // never cached. Same-origin API paths get the same treatment.
  if (url.origin !== self.location.origin) return
  if (url.pathname.startsWith('/api/')) return

  if (request.mode === 'navigate') {
    // Network-first so deploys land immediately; offline, serve the cached
    // shell (the SPA then renders and API calls fail gracefully), falling
    // back to the static offline page if the shell was never cached.
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone()
            caches.open(CACHE_NAME).then((cache) => cache.put('/index.html', copy))
          }
          return response
        })
        .catch(async () => {
          const cache = await caches.open(CACHE_NAME)
          return (await cache.match('/index.html')) || cache.match('/offline.html')
        }),
    )
    return
  }

  if (isStaticAsset(url, request)) {
    // Cache-first: /assets/ filenames are content-hashed by Vite, so a hit
    // is always the right bytes; misses are fetched and stored for offline.
    event.respondWith(
      caches.match(request).then(
        (cached) =>
          cached ||
          fetch(request).then((response) => {
            if (response.ok && response.type === 'basic') {
              const copy = response.clone()
              caches.open(CACHE_NAME).then((cache) => cache.put(request, copy))
            }
            return response
          }),
      ),
    )
  }
  // Any other same-origin GET: default network handling, never cached.
})
