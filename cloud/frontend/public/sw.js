// Never store vehicle records or authenticated responses in the offline cache.
// stamp-sw.mjs writes a hash of this build into the marker after Vite runs.
const CACHE = "touareg-shell-__BUILD_ID__";
self.addEventListener("install", (e) =>
  e.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE);
      const html = await fetch("/", { cache: "reload" });
      const paths = [
        ...(await html.clone().text()).matchAll(
          /(?:src|href)="(\/assets\/[^"]+)"/g,
        ),
      ].map((m) => m[1]);
      await cache.addAll([
        ...paths,
        "/touareg-cr.webp",
        "/icon.svg",
        "/vw.svg",
        "/manifest.webmanifest",
        "/192.png",
        "/512.png",
        "/vw-180.png",
        "/vw-192.png",
        "/vw-512.png",
        "/vw-maskable-512.png",
      ]);
      await cache.put("/", html);
      await self.skipWaiting();
    })(),
  ),
);
self.addEventListener("activate", (e) => {
  e.waitUntil(
    (async () => {
      for (const key of await caches.keys())
        if (key.startsWith("touareg-shell-") && key !== CACHE)
          await caches.delete(key);
      await self.clients.claim();
    })(),
  );
});
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (
    u.origin !== location.origin ||
    u.pathname.startsWith("/api/") ||
    e.request.method !== "GET"
  )
    return;
  e.respondWith(
    fetch(e.request).catch(() =>
      caches.match(e.request.mode === "navigate" ? "/" : e.request),
    ),
  );
});
