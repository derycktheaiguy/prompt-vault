// Network-only service worker for Prompt Vault.
//
// It exists so the app can be installed as a PWA. It never writes to the Cache
// API: every GET is fetched from the network, so HTML and API responses are
// never stale and nothing is available offline. API requests are deliberately
// left alone so the browser handles them exactly as it would without a worker.
self.addEventListener("install", () => {
  // No precache: there is nothing to populate.
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (
    event.request.method !== "GET" ||
    url.origin !== self.location.origin ||
    url.pathname.startsWith("/api/")
  ) {
    return;
  }
  // Let the browser's normal HTTP cache do its job; never serve stale HTML.
  event.respondWith(fetch(event.request));
});
