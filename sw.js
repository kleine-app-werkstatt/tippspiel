// Offline-Cache. Bei Änderungen VERSION erhöhen.
const VERSION = "tipp-5";
const SHELL = ["./", "index.html", "styles.css", "app.js", "manifest.webmanifest", "icons/icon-180.png", "icons/icon-192.png",
  "fonts/nunito-latin-wght-normal.woff2", "fonts/nunito-latin-ext-wght-normal.woff2"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== VERSION).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
// Immer beim Server nachfragen (kein 10-Minuten-Browser-Cache)
const fresh = (req) => new Request(req.url, { cache: "no-cache", credentials: "same-origin" });
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  // Netz zuerst (Daten und Updates sofort), offline aus dem Cache
  e.respondWith(fetch(fresh(e.request)).then((r) => {
    if (r.ok) { const c = r.clone(); const key = url.pathname.includes("/data/") ? url.pathname.replace(/^.*\/data\//, "data/") : e.request; caches.open(VERSION).then((ca) => ca.put(key, c)); }
    return r;
  }).catch(() => url.pathname.includes("/data/") ? caches.match(url.pathname.replace(/^.*\/data\//, "data/")) : caches.match(e.request, { ignoreSearch: true })));
});
