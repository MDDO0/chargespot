const CACHE_NAME = 'chargespot-driver-v1';
const ASSETS = ['/driver/', '/driver/index.html', '/driver/styles.css', '/driver/app.js', '/shared/theme.css', '/shared/api-client.js'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(ASSETS)).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener('fetch', (event) => {
  if (event.request.url.includes('/api/')) return;
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
