import * as i from '$lib/icons.js';
import { t } from './i18n.svelte.js';

const MAP = {
  'clear-night': i.mdiWeatherNight,
  cloudy: i.mdiWeatherCloudy,
  exceptional: i.mdiAlertCircle,
  fog: i.mdiWeatherFog,
  hail: i.mdiWeatherHail,
  lightning: i.mdiWeatherLightning,
  'lightning-rainy': i.mdiWeatherLightningRainy,
  partlycloudy: i.mdiWeatherPartlyCloudy,
  pouring: i.mdiWeatherPouring,
  rainy: i.mdiWeatherRainy,
  snowy: i.mdiWeatherSnowy,
  'snowy-rainy': i.mdiWeatherSnowyRainy,
  sunny: i.mdiWeatherSunny,
  windy: i.mdiWeatherWindy,
  'windy-variant': i.mdiWeatherWindyVariant
};
export const weatherIcon = (c) => MAP[c] ?? i.mdiWeatherPartlyCloudy;

// ---- Wetterstation (z. B. Ecowitt) -------------------------------------------------------------

const DIRS = ['N', 'NNO', 'NO', 'ONO', 'O', 'OSO', 'SO', 'SSO', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];
/** Windrichtung in Grad (woher er kommt) → „SW“ */
export const compass = (deg) => (deg == null ? '–' : DIRS[Math.round((((deg % 360) + 360) % 360) / 22.5) % 16]);

// Obergrenzen der Beaufort-Stufen in km/h
const BFT = [1, 6, 12, 20, 29, 39, 50, 62, 75, 89, 103, 118];
const BFT_NAMES = [
  t('Windstill'), t('Leiser Zug'), t('Leichte Brise'), t('Schwache Brise'), t('Mäßige Brise'), t('Frische Brise'),
  t('Starker Wind'), t('Steifer Wind'), t('Stürmischer Wind'), t('Sturm'), t('Schwerer Sturm'), t('Orkanartiger Sturm'), t('Orkan')
];
/** km/h → { bft, name } */
export function beaufort(kmh) {
  if (kmh == null) return { bft: null, name: '–' };
  const bft = BFT.findIndex((top) => kmh < top);
  const b = bft < 0 ? 12 : bft;
  return { bft: b, name: BFT_NAMES[b] };
}

/** Beginn der Stufen ab 2 Bft: [{ v: 6, bft: 2 }, { v: 12, bft: 3 }, …] */
export const BFT_STEPS = BFT.slice(1).map((v, k) => ({ v, bft: k + 2 }));

const DIRS8 = ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW'];

/**
 * Wind der letzten 24 Stunden aus Rohwerten ({ t, v }, v null = keine Meldung, zeitlich sortiert):
 * je volle Stunde Mittel, stärkste Böe und Richtung (Vektormittel nach Stärke; light = Mittel unter
 * 1 km/h, calm = kaum Wind), dazu Tagesmittel, Spitzenböe, Anteil Windstille und Hauptrichtung.
 * Abgetastet alle 10 s – die Station meldet alle 16 s, es geht also keine Böe verloren, und lange
 * gleiche Werte zählen nach ihrer Dauer.
 */
export function windDay(speed, gust, dir, now = Date.now()) {
  const H = 36e5;
  const first = Math.floor(now / H) * H - 23 * H;
  const at = (pts) => {
    let i = -1;
    return (t) => {
      while (i + 1 < pts.length && pts[i + 1].t <= t) i++;
      return i < 0 ? null : pts[i].v;
    };
  };
  const sp = at(speed), gu = at(gust), di = at(dir);
  const hours = Array.from({ length: 24 }, (_, k) => ({ t: first + k * H, n: 0, w: 0, sum: 0, gust: null, x: 0, y: 0 }));
  const sectors = new Array(8).fill(0);
  let n = 0, sum = 0, calm = 0, windy = 0;
  for (let t = first; t <= now; t += 1e4) {
    const s = sp(t), g = gu(t), d = di(t);
    const h = hours[Math.min(23, Math.floor((t - first) / H))];
    if (g != null) h.gust = Math.max(h.gust ?? 0, g);
    if (s == null) continue;
    h.n++; h.sum += s; n++; sum += s;
    if (s < 1) { calm++; continue; }
    if (d == null) continue;
    const a = (d * Math.PI) / 180;
    h.w++;
    h.x += s * Math.sin(a);
    h.y += s * Math.cos(a);
    sectors[Math.round((((d % 360) + 360) % 360) / 45) % 8]++;
    windy++;
  }

  let peak = null;
  const held = at(gust)(first);
  if (held != null) peak = { t: first, v: held };
  for (const p of gust) if (p.t > first && p.v != null && (!peak || p.v > peak.v)) peak = p;

  const main = windy ? sectors.indexOf(Math.max(...sectors)) : -1;
  return {
    hours: hours.map((h) => {
      const mean = h.n ? h.sum / h.n : null;
      // Richtung, sobald es wenigstens ein Zehntel der Stunde Wind gab
      const calmHour = h.n > 0 && h.w < h.n / 10;
      return {
        t: h.t,
        mean,
        gust: h.gust,
        calm: calmHour,
        light: mean != null && mean < 1,
        dir: calmHour || (!h.x && !h.y) ? null : ((Math.atan2(h.x, h.y) * 180) / Math.PI + 360) % 360
      };
    }),
    mean: n ? sum / n : null,
    calm: n ? calm / n : null,
    peak,
    main: main < 0 ? null : DIRS8[main],
    share: main < 0 ? null : sectors[main] / windy
  };
}

/** UV-Index nach WHO: Stufe, Farbe, Rat */
export const UV_LEVELS = [
  { from: 0, to: 3, name: t('Niedrig'), color: 'var(--good)', tip: t('Kein Schutz nötig') },
  { from: 3, to: 6, name: t('Mäßig'), color: 'var(--warning)', tip: t('Mittags Schatten suchen') },
  { from: 6, to: 8, name: t('Hoch'), color: 'var(--s2)', tip: t('Sonnenschutz nötig') },
  { from: 8, to: 11, name: t('Sehr hoch'), color: 'var(--critical)', tip: t('Mittags drinnen bleiben') },
  { from: 11, to: 14, name: t('Extrem'), color: 'var(--s7)', tip: t('Sonne meiden') }
];
export const uvLevel = (uv) => (uv == null ? null : (UV_LEVELS.find((l) => uv < l.to) ?? UV_LEVELS.at(-1)));

/** Änderung des Luftdrucks in 3 Stunden (hPa) → Tendenz wie im Wetterbericht */
export function pressureTrend(delta) {
  if (delta == null) return null;
  if (delta >= 3.5) return { text: t('stark steigend'), dir: 1 };
  if (delta >= 1) return { text: t('steigend'), dir: 1 };
  if (delta <= -3.5) return { text: t('stark fallend'), dir: -1 };
  if (delta <= -1) return { text: t('fallend'), dir: -1 };
  return { text: t('gleichbleibend'), dir: 0 };
}

/** Regenrate (mm/h) → Wort */
export function rainWord(rate) {
  if (!rate) return t('Trocken');
  if (rate < 0.5) return t('Nieseln');
  if (rate < 2.5) return t('Leichter Regen');
  if (rate < 10) return t('Mäßiger Regen');
  if (rate < 50) return t('Starker Regen');
  return t('Wolkenbruch');
}
