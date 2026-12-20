// Beim Bauen erzeugt: Symbol je Meldungsart und Bereichsfarbe je Seite. Der Service Worker
// zeichnet damit das Symbol der Meldung am Handy (static/sw.js).
import { json } from '@sveltejs/kit';
import { mdiBellRing } from '@mdi/js';
import { areas } from '$lib/pages.js';
import { AREA_FILL, NOTIFY_ICONS, onArea } from '$lib/notify.js';
import { ICONS } from '$lib/iconNames.js';

export const prerender = true;
export const trailingSlash = 'never';

export function GET() {
  return json({
    icons: { ...NOTIFY_ICONS, '*': mdiBellRing },
    // Icon names a notification may carry (`icon` in the configuration)
    named: ICONS,
    pages: Object.fromEntries(areas().flatMap((a) => a.pages.map((p) => [p.href, a.id]))),
    colors: Object.fromEntries(Object.entries(AREA_FILL).map(([id, fill]) => [id, [fill, onArea(id)]]))
  });
}
