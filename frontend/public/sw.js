// Garde l'application (jamais les données) pour que la capture marche sans réseau.
const CACHE = "scelle-v4";

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.add("/")).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((noms) => Promise.all(noms.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  if (e.request.mode === "navigate") {
    e.respondWith(fetch(e.request).then((r) => {
      if (r.ok) { const copie = r.clone(); caches.open(CACHE).then((c) => c.put("/", copie)); }
      return r;
    }).catch(() => caches.match("/")));
  } else if (url.pathname.startsWith("/assets/") || url.pathname === "/icone.svg") {
    // Le nom de ces fichiers change à chaque version : la copie locale est toujours la bonne.
    e.respondWith(caches.match(e.request).then((local) => local ?? fetch(e.request).then((r) => {
      if (r.ok) { const copie = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copie)); }
      return r;
    })));
  }
});
// La première page se charge avant l'activation : elle transmet la liste de ses fichiers.
self.addEventListener("message", (e) => {
  if (Array.isArray(e.data)) e.waitUntil(caches.open(CACHE).then((c) => c.addAll(e.data)));
});
