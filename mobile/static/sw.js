// NBS PREMIUM Mobile: оболочка открывается и без сети; данные и видео всегда берутся с сервера.
const C = "nbs-mobile-v1";
const SHELL = ["/", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(C).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api/") || u.pathname.startsWith("/f/")) return;
  if (u.pathname.startsWith("/engine/")) {           // превью стилей и 3D-студия: из кэша, если уже открывали
    e.respondWith(caches.open(C).then(c => c.match(e.request).then(r => r || fetch(e.request).then(n => { if (n.ok) c.put(e.request, n.clone()); return n; }))));
    return;
  }
  e.respondWith(fetch(e.request).then(n => { if (n.ok) { const k = n.clone(); caches.open(C).then(c => c.put(e.request, k)); } return n; }).catch(() => caches.match(e.request).then(r => r || caches.match("/"))));
});
