/// <reference types="@sveltejs/kit" />
// Nur die App-Hülle (HTML, JS, CSS, Schrift, Icons) liegt im Cache, damit „Zuhause“ vom
// Startbildschirm sofort öffnet. Antworten von /api werden nie gecacht: Zustände sind live oder
// sichtbar „HA getrennt“, nie ein stiller alter Stand. Kamerabilder laufen ebenfalls über /api.
import { build, files, prerendered, version } from '$service-worker';

const CACHE = `shell-${version}`;
const SHELL = [...build, ...files, ...prerendered];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.startsWith('/api')) return; // immer direkt ans Netz

  // Hülle: zuerst Netz (neue Version nach dem Ausrollen), Cache nur, wenn das Netz fehlt
  event.respondWith(
    fetch(event.request)
      .then((res) => {
        if (res.ok && SHELL.includes(url.pathname)) {
          const copy = res.clone();
          caches.open(CACHE).then((cache) => cache.put(event.request, copy));
        }
        return res;
      })
      .catch(async () => (await caches.match(event.request)) ?? (await caches.match('/')) ?? Response.error())
  );
});
