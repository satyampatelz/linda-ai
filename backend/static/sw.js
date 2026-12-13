/* Linda service worker — caches the app shell so the UI loads instantly
   and the app can be installed on the Android home screen.
   Only the shell files below are cached. Every other request — every
   API call (/chat, /health, /browser, /backup, /connections, /tasks,
   /settings, ...) — always goes to the network. Caching API GETs
   once served stale answers (e.g. an empty bookmark list cached at
   first load, shown again after a bookmark was added). */
var CACHE_NAME = "linda-shell-v36";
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
      // No-cache fetches: a plain cache.addAll can be served a stale
      // file from the browser's HTTP cache (the server sends no
      // Cache-Control, and an old Last-Modified makes the browser
      // treat the shell as fresh for hours by heuristic), so a new
      // app version would install with the OLD shell cached.
      return Promise.all(SHELL_FILES.map(function (url) {
        return fetch(new Request(url, { cache: "no-cache" })).then(
          function (resp) {
            // Never cache an error response as the shell: offline,
            // the app would boot into that 404/500 forever.
            if (resp.ok) return cache.put(url, resp);
          });
      }));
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
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", function (event) {
  var url = new URL(event.request.url);

  // Only the app shell is cached. Everything else — every API call —
  // always goes to the network, so the UI never shows a stale cached
  // answer (e.g. an empty bookmark list cached at first load, shown
  // again after a bookmark was added and the page reloaded).
  // Same-origin only: a cross-origin URL that happens to end in
  // /app.js is not our shell and must never be cached as one.
  var isShell = url.origin === self.location.origin &&
    SHELL_FILES.indexOf(url.pathname) !== -1;
  if (!isShell) {
    event.respondWith(fetch(event.request));
    return;
  }

  // Shell code (html/js/css/manifest): network first so an updated
  // server is never masked by a stale cached shell, cache as the
  // offline fallback. Icons: cache first (they rarely change).
  // The fetch is no-cache, not a plain fetch: with no Cache-Control
  // from the server, the browser's HTTP cache can serve a stale shell
  // for hours by heuristic (old Last-Modified), which used to defeat
  // this network-first branch entirely — reloads kept the old app.js
  // even after the server file changed. no-cache still revalidates
  // cheaply (ETag → 304 when nothing changed).
  var isCode = /\.(html|js|css|json)$/.test(url.pathname) ||
    url.pathname === "/";
  if (isCode) {
    event.respondWith(
      fetch(event.request, { cache: "no-cache" }).then(function (resp) {
        if (resp.ok) {
          var copy = resp.clone();
          caches.open(CACHE_NAME).then(function (cache) {
            cache.put(event.request, copy);
          });
        }
        return resp;
      }).catch(function () {
        return caches.match(event.request).then(function (cached) {
          if (cached) return cached;
          // Offline navigation with no exact match (e.g. "/?x=1"):
          // serve the cached shell instead of a browser error page.
          if (event.request.mode === "navigate") {
            return caches.match("/");
          }
          return cached;
        });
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
