// Offline-Unterstützung: App-Hülle cachen, eigene Dateien immer zuerst frisch aus dem Netz holen.
// Fremde Schnittstellen (ÖV, Wetter, Stadt, Karte) werden nicht zwischengespeichert.
const CACHE = "assistant-v15";
const SHELL = ["./", "index.html", "manifest.webmanifest", "icons/icon-192.png", "icons/favicon.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)));
  self.skipWaiting();
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  const schluessel = url.origin + url.pathname;          // ohne ?t=… (Cache-Buster)
  e.respondWith(
    fetch(e.request).then(r => {
      if (r.ok) { const kopie = r.clone(); caches.open(CACHE).then(c => c.put(schluessel, kopie)); }
      return r;
    }).catch(() => caches.match(schluessel))
  );
});
