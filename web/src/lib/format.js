// Numbers, dates and HA states for display – in the language of the dashboard.
import { conf, opt } from '$lib/config.svelte.js';
import { lang, t } from '$lib/i18n.svelte.js';

/** Number and date format: from the configuration, otherwise by language */
export const locale = () => conf.general.locale || (lang.code === 'de' ? 'de-AT' : 'en-GB');

const cache = new Map();
function cached(kind, options) {
  const key = `${locale()}|${kind}|${JSON.stringify(options)}`;
  let f = cache.get(key);
  if (!f) {
    const Ctor = { n: Intl.NumberFormat, d: Intl.DateTimeFormat, r: Intl.RelativeTimeFormat }[kind];
    f = new Ctor(locale(), options);
    cache.set(key, f);
  }
  return f;
}
const n = (d) => cached('n', { maximumFractionDigits: d, minimumFractionDigits: 0 });
const date = (options) => (v) => (v ? cached('d', options).format(new Date(v)) : '–');

/** Number with at most d decimals; null → – */
export const fmt = (v, d = 1) => (v == null || !Number.isFinite(+v) ? '–' : n(d).format(+v));
/** Power: below 1 kW in W, above in kW */
export function fmtW(v) {
  if (v == null) return '–';
  return Math.abs(v) >= 1000 ? `${fmt(v / 1000, 1)} kW` : `${fmt(v, 0)} W`;
}
/** Currency symbol of the energy module (default €) */
export const currency = () => opt('energy', 'currency') ?? '€';
export const fmtEur = (v, d = 3) => (v == null ? '–' : `${fmt(v, d)} ${currency()}`);

export const fmtClock = date({ hour: '2-digit', minute: '2-digit' });
export const fmtDay = date({ weekday: 'short', day: '2-digit', month: '2-digit' });
export const fmtWeekday = date({ weekday: 'short' });
export const fmtDate = date({ day: '2-digit', month: '2-digit' });
export const fmtDateTime = date({ dateStyle: 'short', timeStyle: 'short' });
/** „Oct 26“ */
export const fmtMonth = date({ month: 'short', year: '2-digit' });
/** „October 2026“ */
export const fmtMonthLong = date({ month: 'long', year: 'numeric' });
/** „Monday, 3 March“ */
export const fmtLongDay = date({ weekday: 'long', day: 'numeric', month: 'long' });

/** „5 minutes ago“ */
export function fmtAgo(v) {
  if (!v) return '–';
  const rtf = cached('r', { numeric: 'auto' });
  const s = (new Date(v).getTime() - Date.now()) / 1000;
  const a = Math.abs(s);
  if (a < 60) return rtf.format(Math.round(s), 'second');
  if (a < 3600) return rtf.format(Math.round(s / 60), 'minute');
  if (a < 86400) return rtf.format(Math.round(s / 3600), 'hour');
  return rtf.format(Math.round(s / 86400), 'day');
}

/** Hours as „1 h 20 min“ */
export function fmtHours(h) {
  if (h == null || !Number.isFinite(+h)) return '–';
  const m = Math.round(+h * 60);
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`;
}

/** HH:MM:SS (timer left) → „20 min“ */
export function fmtRemaining(v) {
  if (!v) return '–';
  const [h, m, s] = v.split(':').map(Number);
  return fmtHours(h + m / 60 + (s || 0) / 3600);
}

// HA states → words (German source, English in i18n/en.js)
const LABELS = {
  on: t('An'), off: t('Aus'), unavailable: t('Nicht erreichbar'), unknown: t('Unbekannt'),
  home: t('Zuhause'), not_home: t('Unterwegs'), open: t('Offen'), closed: t('Zu'), opening: t('Öffnet'), closing: t('Schließt'),
  locked: t('Verriegelt'), unlocked: t('Entriegelt'), locking: t('Verriegelt …'), unlocking: t('Entriegelt …'), jammed: t('Blockiert'),
  docked: t('In der Station'), cleaning: t('Saugt'), returning: t('Fährt zurück'), paused: t('Pausiert'), idle: t('Bereit'), error: t('Fehler'),
  heat: t('Heizen'), cool: t('Kühlen'), auto: t('Automatik'), heat_cool: t('Heizen/Kühlen'), dry: t('Entfeuchten'), fan_only: t('Lüften'),
  heating: 'heizt', cooling: t('kühlt'), drying: 'entfeuchtet', fan: t('lüftet'), preheating: t('heizt vor'),
  active: t('Läuft'), running: t('Druckt'), finish: t('Fertig'), failed: t('Fehlgeschlagen'), prepare: t('Vorbereitung'), pause: t('Pausiert'), offline: 'Offline',
  smart: 'Smart', pv: t('Nur PV'), minpv: t('Min + PV'), now: t('Schnell'),
  'clear-night': t('Klar'), sunny: t('Sonnig'), partlycloudy: t('Teils bewölkt'), cloudy: t('Bewölkt'), rainy: t('Regen'), pouring: t('Starkregen'),
  snowy: t('Schnee'), 'snowy-rainy': t('Schneeregen'), fog: t('Nebel'), hail: t('Hagel'), lightning: t('Gewitter'), 'lightning-rainy': t('Gewitter'),
  windy: t('Windig'), 'windy-variant': t('Windig'), exceptional: t('Unwetter'),
  day: t('Tag'), night: t('Nacht'), no_error: t('Kein Fehler'), printing: t('Druckt'), init: t('Startet'), slicing: t('Slicen'),
  not_connected: t('Kein Netz'), grid: t('Netz'), generator: 'Generator', shore_power: t('Landstrom'), inverting: t('Wechselrichter')
};
export const label = (s) => (LABELS[s] ? t(LABELS[s]) : typeof s === 'string' ? s.replaceAll('_', ' ') : '–');

/** Markup on the market price per kWh (net) and VAT in % – options of the energy module */
const markup = () => +(opt('energy', 'price_markup') ?? 0);
const vat = () => +(opt('energy', 'price_vat') ?? 0) / 100;
/** End price from the market price: (market + markup) × (1 + VAT) */
export const endPrice = (p) => (p == null ? null : (p + markup()) * (1 + vat()));
/** End price in parts: market net, markup, VAT */
export const priceParts = (p) => (p == null ? null : { net: p, fees: markup(), tax: (p + markup()) * vat() });
