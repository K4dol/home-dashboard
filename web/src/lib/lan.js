// Server und Netzwerk (Backend /api/server, /api/network, /api/speedtest): Abfrage und Formate
import { api } from '$lib/api.js';
import { fmt, fmtHours } from '$lib/format.js';
import { t } from '$lib/i18n.svelte.js';

export const serverOverview = () => api('/server');
export const serverLinks = () => api('/server/links');
export const networkOverview = () => api('/network');
export const shellyOverview = () => api('/shelly');
export const speedtest = (days) => api(`/speedtest?days=${days}`);
export const runSpeedtest = () => api('/speedtest/run', { method: 'POST' });

/** Bytes in 1024er-Schritten: „3,4 GiB“, ab 10 ohne Nachkommastelle */
export function fmtBytes(v) {
  if (v == null || !Number.isFinite(+v)) return '–';
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB'];
  let x = +v;
  let k = 0;
  while (Math.abs(x) >= 1024 && k < units.length - 1) {
    x /= 1024;
    k++;
  }
  return `${fmt(x, k && Math.abs(x) < 10 ? 1 : 0)} ${units[k]}`;
}

/** Bit/s: „12,3 Mbit/s“ */
export function fmtBits(v) {
  if (v == null || !Number.isFinite(+v)) return '–';
  const units = ['bit/s', 'kbit/s', 'Mbit/s', 'Gbit/s'];
  let x = +v;
  let k = 0;
  while (Math.abs(x) >= 1000 && k < units.length - 1) {
    x /= 1000;
    k++;
  }
  return `${fmt(x, x < 10 && k ? 1 : 0)} ${units[k]}`;
}

/** Laufzeit in Sekunden: „12 Tage 4 h“, unter einem Tag „3 h 20 min“ */
export function fmtUptime(s) {
  if (!s || !Number.isFinite(+s)) return '–';
  const d = Math.floor(s / 86400);
  if (!d) return fmtHours(s / 3600);
  const h = Math.floor((s % 86400) / 3600);
  return `${d === 1 ? t('1 Tag') : t('{n} Tage', { n: d })}${h ? ` ${h} h` : ''}`;
}

export const pct = (a, b) => (a != null && b ? (a / b) * 100 : null);

/** Ton einer Auslastung in Prozent */
export const loadTone = (p) => (p == null ? 'off' : p >= 90 ? 'red' : p >= 75 ? 'yellow' : 'green');

/** Hinweis für eine Quelle ohne Zugangsdaten bzw. mit Fehler; null = Daten da */
export function sourceProblem(src) {
  if (!src) return null;
  if (src.missing) return t('Nicht eingerichtet – in der Server-.env fehlt {a}.', { a: src.missing.join(', ') });
  if (src.error) return src.error;
  return null;
}

/** Host einer Adresse ohne Schema und Schrägstrich: „192.0.2.8:9443“, „pihole.example.com/admin“ */
export function shortUrl(url) {
  return url ? url.replace(/^[a-z]+:\/\//, '').replace(/\/$/, '') : null;
}
