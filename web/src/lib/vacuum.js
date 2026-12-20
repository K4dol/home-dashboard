// Staubsauger (Dreame, einer je Geschoss): Räume, Voreinstellungen, Start über das Backend und Umrechnung
// Sauger-Koordinaten (mm) → Pixel im Kartenbild.
import { api } from './api.js';
import { attr, clock, entity } from './ha.svelte.js';

import { conf } from './config.svelte.js';
import { ICONS, iconPath } from './iconNames.js';
import { lang } from './i18n.svelte.js';
import { t } from './i18n.svelte.js';

// Robot vacuums from the configuration (vacuum: in dashboard.yaml). `key` is what the backend
// knows them by (it sets the options before each start), segment numbers come from the vacuum
// app (attribute `rooms` of the map).
export function robots() {
  return conf.vacuum.map((v) => {
    const obj = v.entity.split('.')[1];
    return {
      key: v.key,
      floor: v.floor,
      name: v.name,
      vac: v.entity,
      map: v.map || `camera.${obj}_map`,
      prefix: `sensor.${obj}_`,
      exclude: v.exclude ?? [],
      names: v.names ?? {},
      base: v.description ?? '',
      presets: (v.presets ?? []).map((p) => ({
        ...p,
        icon: iconPath(p.icon, ICONS.broom),
        rooms: p.rooms?.length ? p.rooms : null,
        except: p.except?.length ? p.except : null
      }))
    };
  });
}
export const robot = (key) => robots().find((r) => r.key === key) ?? robots()[0];

// Verliert die Dreame-Integration den Sauger, bleibt der letzte Zustand stehen (nicht
// „unavailable“). Ein echter Lauf meldet sich viel öfter; so lange ohne Änderung = eingefroren.
const STALE_MS = 3 * 3600_000;
// Nach dem Start bereitet er sich erst in der Station vor (Mopp, Wasser) und meldet so lange
// „docked“ mit `started`; danach fährt er los
const PREPARE_MS = 10 * 60_000;
const age = (iso) => (iso ? clock.now - Date.parse(iso) : NaN); // NaN: jeder Vergleich falsch

/**
 * Was der Sauger gerade tut, für „Läuft gerade“, Punkt und Startsperre: cleaning, returning,
 * paused, error, preparing (Auftrag angenommen, noch in der Station), stale (letzter Stand
 * „unterwegs“, aber seit Stunden keine Meldung) oder null (in Ruhe).
 * Gleich halten mit activity() in src/homedash/vacuum.py.
 */
export function activity(robot) {
  const e = entity(robot.vac);
  if (!e) return null;
  if (e.state === 'cleaning' || e.state === 'returning') return age(e.last_updated) > STALE_MS ? 'stale' : e.state;
  if (e.state === 'paused' || e.state === 'error') return e.state;
  if (e.state === 'docked' && e.attributes?.started && age(e.last_changed) < PREPARE_MS) return 'preparing';
  return null;
}
/** Unterwegs im Sinn von „Läuft gerade“ und dem Punkt am Umschalter */
export const active = (robot) => !['stale', null].includes(activity(robot));
/** Anzeige zu activity(), sonst der HA-Zustand */
export const ACTIVITY = { preparing: t('Startet in der Station'), stale: t('Keine Verbindung') };

// Namen aus der Dreame-App (englisch) → deutsch; eigene Namen bleiben, wie sie sind
const NAMES = {
  Bathroom: t('Bad'), Hallway: t('Flur'), 'Living Room': t('Wohnzimmer'), Kitchen: t('Küche'),
  'Master Bedroom': t('Schlafzimmer'), 'Secondary Bedroom': t('Kinderzimmer'), 'Recreation Area': t('Freizeitraum'),
  'Dining Room': t('Esszimmer'), Study: t('Arbeitszimmer'), Office: t('Büro'), Balcony: t('Balkon'),
  'Utility Room': t('Abstellraum'), Closet: t('Schrankraum'), 'Fitness Area': t('Fitnessraum')
};
export const roomName = (name, own = {}) =>
  own[name] ??
  (lang.code === 'de' ? (NAMES[name] ?? String(name ?? '').replace(/^Room (\d+)$/, t('Raum $1'))) : String(name ?? ''));

/** Räume der Karte in der Putz-Reihenfolge des Saugers: { id, name, x0, y0, x1, y1, x, y } */
export function rooms(robot) {
  const list = Object.values(attr(robot.map, 'rooms') ?? {}).filter((r) => r.visibility !== 'Hidden' && !robot.exclude.includes(r.room_id));
  const order = attr(robot.vac, 'cleaning_sequence') ?? [];
  const pos = (id) => (order.includes(id) ? order.indexOf(id) : order.length);
  return list
    .map((r) => ({ ...r, id: r.room_id, name: roomName(r.name, robot.names) }))
    .sort((a, b) => pos(a.id) - pos(b.id));
}

/** Räume einer Voreinstellung; null = ganze Wohnung (ohne die ausgeschlossenen, macht das Backend) */
export function presetRooms(p, all) {
  if (p.rooms) return p.rooms;
  if (p.except) return all.map((r) => r.id).filter((id) => !p.except.includes(id));
  return null;
}

export const startClean = (robot, rooms, options = {}) =>
  api(`/vacuum/${robot.key}/clean`, { method: 'POST', body: JSON.stringify({ rooms, options }) });

/**
 * Sauger-mm → Bildpixel aus den drei Kalibrierpunkten der Karte (Ursprung, +1000 in x, +1000 in y).
 * Gibt null zurück, solange die Karte keine liefert.
 */
export function projector(points) {
  if (!Array.isArray(points) || points.length < 3) return null;
  const [o, px, py] = points;
  const dx = px.vacuum.x - o.vacuum.x;
  const dy = py.vacuum.y - o.vacuum.y;
  if (!dx || !dy) return null;
  const ax = { x: (px.map.x - o.map.x) / dx, y: (px.map.y - o.map.y) / dx };
  const ay = { x: (py.map.x - o.map.x) / dy, y: (py.map.y - o.map.y) / dy };
  return (x, y) => ({
    x: o.map.x + (x - o.vacuum.x) * ax.x + (y - o.vacuum.y) * ay.x,
    y: o.map.y + (x - o.vacuum.x) * ax.y + (y - o.vacuum.y) * ay.y
  });
}
