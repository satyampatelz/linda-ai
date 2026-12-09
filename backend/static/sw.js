/* Linda service worker — caches the app shell so the UI loads instantly
   and the app can be installed on the Android home screen.
   Only the shell files below are cached. Every other request — every
   API call (/chat, /health, /browser, /backup, /connections, /tasks,
   /settings, ...) — always goes to the network. Caching API GETs
   once served stale answers (e.g. an empty bookmark list cached at
   first load, shown again after a bookmark was added). */
var CACHE_NAME = "linda-shell-v32";
var SHELL_FILES = [
  "/",
  "/index.html",
  "/style.css",
  "/app.js",
  "/manifest.json",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-180.png"
];

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME).then(function (cache) {
      return cache.addAll(SHELL_FILES);
    })
  );
  self.skipWaiting();
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(
        keys.filter(function (k) { return k !== CACHE_NAME; })
          .map(function (k) { return caches.delete(k); })
      );
    })
  );
  self.clients.claim();
});

self.addEventListener("fetch", function (event) {
  var url = new URL(event.request.url);

  // Only the app shell is cached. Everything else — every API call —
  // always goes to the network, so the UI never shows a stale cached
  // answer (e.g. an empty bookmark list cached at first load, shown
  // again after a bookmark was added and the page reloaded).
  var isShell = SHELL_FILES.indexOf(url.pathname) !== -1;
  if (!isShell) {
    event.respondWith(fetch(event.request));
    return;
  }

  // Shell code (html/js/css/manifest): network first so an updated
  // server is never masked by a stale cached shell, cache as the
  // offline fallback. Icons: cache first (they rarely change).
  var isCode = /\.(html|js|css|json)$/.test(url.pathname) ||
    url.pathname === "/";
  if (isCode) {
    event.respondWith(
      fetch(event.request).then(function (resp) {
        var copy = resp.clone();
        caches.open(CACHE_NAME).then(function (cache) {
          cache.put(event.request, copy);
        });
        return resp;
      }).catch(function () {
        return caches.match(event.request);
      })
    );
    return;
  }
  event.respondWith(
    caches.match(event.request).then(function (cached) {
      if (cached) return cached;
      return fetch(event.request);
    })
  );
});
