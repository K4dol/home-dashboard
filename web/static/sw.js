// Service Worker nur für Meldungen (Web-Push) – kein Offline-Cache. Der Inhalt kommt
// verschlüsselt vom Push-Dienst; das Standbild holt der Worker mit der Anmeldung des Geräts.

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

async function dataUrl(blob, type) {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let bin = '';
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return `data:${type};base64,${btoa(bin)}`;
}

async function imageData(path) {
  // Meldungsbilder brauchen eine Adresse ohne Login – also das Bild selbst einbetten
  try {
    const res = await fetch(path, { credentials: 'same-origin' });
    if (!res.ok) return undefined;
    return dataUrl(res, res.headers.get('content-type') || 'image/jpeg');
  } catch {
    return undefined;
  }
}

// Symbol je Meldungsart und Bereichsfarbe je Seite (beim Bauen erzeugt: routes/notify-icons.json)
let meta = null;
async function notifyMeta() {
  if (!meta) {
    const res = await fetch('/notify-icons.json');
    if (res.ok) meta = await res.json();
  }
  return meta;
}

async function draw(size, fill, ink, glyph, share) {
  const canvas = new OffscreenCanvas(size, size);
  const g = canvas.getContext('2d');
  if (fill) {
    // Volle Fläche: Android schneidet das Symbol teils rund zu
    g.fillStyle = fill;
    g.fillRect(0, 0, size, size);
  }
  const s = (size * share) / 24;
  g.translate((size - 24 * s) / 2, (size - 24 * s) / 2);
  g.scale(s, s);
  g.fillStyle = ink;
  g.fill(glyph);
  return dataUrl(await canvas.convertToBlob({ type: 'image/png' }), 'image/png');
}

/** Symbol der Meldung in der Farbe ihres Bereichs (Heizung gelb, Kamera blau …), sonst das App-Symbol */
async function notifyIcons(msg) {
  const fallback = { icon: '/icon-192.png', badge: '/icon-192.png' };
  try {
    if (typeof OffscreenCanvas === 'undefined' || typeof Path2D === 'undefined') return fallback;
    const m = await notifyMeta();
    if (!m) return fallback;
    const path = new URL(msg.url || '/', self.location.origin).pathname;
    const area = m.pages[path] ?? (path.startsWith('/rooms/') ? m.pages['/rooms/'] : null) ?? 'zuhause';
    const [fill, ink] = m.colors[area] ?? m.colors.zuhause;
    const named = msg.icon ? m.named?.[String(msg.icon).replace(/^mdi:/, '')] : null;
    const glyph = new Path2D(named ?? m.icons[msg.kind] ?? m.icons['*']);
    // Badge: einfarbig für die Statusleiste, Android färbt es selbst
    return { icon: await draw(192, fill, ink, glyph, 0.56), badge: await draw(96, null, '#fff', glyph, 0.84) };
  } catch {
    return fallback;
  }
}

self.addEventListener('push', (event) => {
  let msg = {};
  try {
    msg = event.data ? event.data.json() : {};
  } catch {
    msg = { title: 'Home', body: event.data?.text() };
  }
  event.waitUntil(
    (async () => {
      const [image, icons] = await Promise.all([msg.image ? imageData(msg.image) : undefined, notifyIcons(msg)]);
      await self.registration.showNotification(msg.title || 'Home', {
        body: msg.body || '',
        tag: msg.tag,
        renotify: !!msg.tag,
        ...icons,
        image,
        timestamp: Date.now(),
        data: { url: msg.url || '/' }
      });
    })()
  );
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url || '/', self.location.origin).href;
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
      for (const w of windows) {
        if (new URL(w.url).origin === self.location.origin) {
          await w.focus();
          return w.navigate(url);
        }
      }
      return self.clients.openWindow(url);
    })()
  );
});
