// Offline-Unterstützung: App-Hülle cachen, eigene Dateien zuerst frisch aus dem Netz holen.
// Bei schlechtem Empfang nicht endlos warten: nach NETZ_WARTEN die gespeicherte Version nehmen.
// Fremde Schnittstellen (ÖV, Wetter, Stadt, Karte) laufen nicht hier durch (die App merkt sie sich selbst).
const CACHE = "assistant-v58";
const SHELL = ["./", "index.html", "manifest.webmanifest", "icons/icon-192.png", "icons/favicon.png"];
const NETZ_WARTEN = 4000;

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
  // Daten (Menüs, Polizei-Meldungen) merkt sich die App selbst und zeigt dann «offline» an –
  // eine alte Kopie von hier sähe für die App wie frische Daten aus
  if (url.pathname.includes("/data/")) return;
  const schluessel = url.origin + url.pathname;          // ohne ?t=… (Cache-Buster)
  const netz = fetch(e.request).then(r => {
    if (r.ok) { const kopie = r.clone(); return caches.open(CACHE).then(c => c.put(schluessel, kopie)).then(() => r, () => r); }
    return r;
  });
  e.waitUntil(netz.catch(() => {}));                     // auch wenn die gespeicherte Version schon geliefert wurde: Cache auffrischen
  e.respondWith(caches.match(schluessel).then(alt => {
    if (!alt) return netz;                               // noch nichts gespeichert: aufs Netz warten
    const warten = new Promise(ok => setTimeout(() => ok(alt), NETZ_WARTEN));
    return Promise.race([netz.then(r => (r.ok ? r : alt), () => alt), warten]);   // Fehlerseite (z. B. 503) nie statt der App
  }));
});
