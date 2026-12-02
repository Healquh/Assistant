// Offline-Unterstützung: App-Hülle cachen, Daten immer zuerst frisch aus dem Netz holen.
const CACHE = "assistant-v10";
const SHELL = ["./", "index.html", "manifest.webmanifest", "icons/icon-192.png", "icons/favicon.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;  // ÖV-API etc. nicht cachen
  e.respondWith(
    fetch(e.request).then(r => {
      const kopie = r.clone();
      caches.open(CACHE).then(c => c.put(e.request.url.split("?")[0], kopie));
      return r;
    }).catch(() => caches.match(e.request.url.split("?")[0]))
  );
});
