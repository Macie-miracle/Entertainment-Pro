// Lets the Languages page open and work without a connection. Everything else goes to the network as usual.
// Only the app's own code is kept: no account data, recordings or results.
const CACHE = "khmer-app-1";
const PAGE = "/languages";
const isCode = (path) => path.startsWith("/_next/static/") || path.startsWith("/ort/");

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

async function keep(request) {
  const cache = await caches.open(CACHE);
  const hit = await cache.match(request);
  if (hit) return hit;
  const response = await fetch(request);
  if (response.status === 200) await cache.put(request, response.clone());
  return response;
}

// The page tells us what it had already loaded before this worker was running.
self.addEventListener("message", (e) => {
  if (e.data?.type !== "keep") return;
  const paths = e.data.paths.filter(isCode);
  e.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE);
      const page = await fetch(PAGE);
      if (page.ok && !page.redirected) await cache.put(PAGE, page);
      await Promise.all(paths.map((p) => keep(new Request(p)).catch(() => {})));
      e.ports[0]?.postMessage("kept");
    })().catch(() => e.ports[0]?.postMessage("failed")),
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (isCode(url.pathname)) e.respondWith(keep(e.request));
  else if (e.request.mode === "navigate" && url.pathname === PAGE)
    e.respondWith(fetch(e.request).catch(async () => (await (await caches.open(CACHE)).match(PAGE)) ?? Response.error()));
});
