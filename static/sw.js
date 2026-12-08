// Vela service worker: network first, offline fallback to the last copy.
const CACHE_NAME = "vela-v14";
const CORE_ASSETS = [
  "/",
  "/static/styles.css?v=14",
  "/static/app.js?v=14",
  "/static/assets/logo.svg?v=12",
  "/static/assets/icon-192.png?v=12",
  "/manifest.json",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      // cache: "reload" skips the HTTP cache so the offline copy is the current version.
      .then((cache) => cache.addAll(CORE_ASSETS.map((url) => new Request(url, { cache: "reload" }))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (url.pathname.startsWith("/api/")) return;

  // Pages are always revalidated with the server, so a new deploy shows up immediately.
  const network =
    event.request.mode === "navigate"
      ? fetch(url.href, { cache: "no-cache", credentials: "same-origin" })
      : fetch(event.request);

  event.respondWith(network.catch(() => caches.match(event.request, { ignoreSearch: event.request.mode === "navigate" })));
});
