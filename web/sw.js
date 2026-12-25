// Offline: aplikace + data se uloží do mezipaměti při první návštěvě.
const JMENO = "slovicka-v5";
self.addEventListener("install", e => {
  e.waitUntil(caches.open(JMENO).then(c => c.addAll(["./", "index.html", "style.css", "i18n.js", "app.js", "data/index.json"])));
  self.skipWaiting();
});
self.addEventListener("activate", e => e.waitUntil(
  caches.keys().then(k => Promise.all(k.filter(x => x !== JMENO).map(x => caches.delete(x))))
    .then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET") return;
  e.respondWith(fetch(e.request, { cache: "no-cache" }).then(r => {                // síť má přednost, mezipaměť je záloha
    const kopie = r.clone();
    caches.open(JMENO).then(c => c.put(e.request, kopie));
    return r;
  }).catch(() => caches.match(e.request)));
});
