// Auswertungen aus HA-Statistik und -Verlauf: Tageswerte, Läufe, Raster, Ausgleichsgerade

const DAY = 864e5;

/** Statistik-Zeilen → Map Beginn des Zeitraums (ms) → Wert */
export function byDay(rows = [], key = 'change', scale = 1) {
  const out = new Map();
  for (const r of rows) {
    const t = typeof r.start === 'number' ? r.start : Date.parse(r.start);
    if (Number.isFinite(r[key])) out.set(t, r[key] * scale);
  }
  return out;
}

const cache = new Map();
/** Gleiche Abfrage mehrerer Karten nur einmal laden (5 Minuten gültig) */
export function cached(path, loader, ttl = 300000) {
  const hit = cache.get(path);
  if (hit && Date.now() - hit.at < ttl) return hit.promise;
  const promise = loader(path).catch((e) => {
    cache.delete(path);
    throw e;
  });
  cache.set(path, { at: Date.now(), promise });
  return promise;
}

/** Säulen mittig im Tag statt auf Mitternacht */
export const midday = (t) => t + DAY / 2;

/** Ausgleichsgerade y = a + b·x nach kleinsten Quadraten; null bei zu wenig Streuung */
export function linearFit(points) {
  const n = points.length;
  if (n < 3) return null;
  const mx = points.reduce((s, p) => s + p.x, 0) / n;
  const my = points.reduce((s, p) => s + p.y, 0) / n;
  let sxx = 0;
  let sxy = 0;
  let syy = 0;
  for (const p of points) {
    sxx += (p.x - mx) ** 2;
    sxy += (p.x - mx) * (p.y - my);
    syy += (p.y - my) ** 2;
  }
  if (sxx < 1e-9) return null;
  const b = sxy / sxx;
  const r2 = syy > 0 ? (sxy * sxy) / (sxx * syy) : 0;
  return { a: my - b * mx, b, r2 };
}

/**
 * Läufe aus dem Verlauf eines Ein/Aus-Sensors: [{ start, end, running }].
 * Der erste Punkt ist der Zustand am Fensteranfang – läuft er da schon, ist das kein Start.
 */
export function runs(points, now = Date.now()) {
  const out = [];
  let cur = null;
  points.forEach((p, i) => {
    if (p.s === 'on' && !cur) cur = { start: p.t, end: null, running: true, counted: i > 0 };
    else if (p.s !== 'on' && cur) {
      out.push({ ...cur, end: p.t, running: false });
      cur = null;
    }
  });
  if (cur) out.push({ ...cur, end: now });
  return out;
}

/** Lokaler Tagesbeginn */
export function dayStart(t) {
  const d = new Date(t);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}


/**
 * Mehrere Verläufe auf ein gemeinsames Raster bringen (letzter Wert gilt) und je Rasterpunkt
 * f(werte) berechnen. series: { key: [{ t, v }] } → [{ t, v }]
 */
export function combine(series, step, f, start, end) {
  const keys = Object.keys(series);
  const idx = Object.fromEntries(keys.map((k) => [k, 0]));
  const cur = Object.fromEntries(keys.map((k) => [k, null]));
  const out = [];
  for (let t = Math.ceil(start / step) * step; t <= end; t += step) {
    for (const k of keys) {
      const pts = series[k];
      while (idx[k] < pts.length && pts[idx[k]].t <= t) cur[k] = pts[idx[k]++].v;
    }
    const v = f(cur);
    if (v != null && Number.isFinite(v)) out.push({ t, v });
  }
  return out;
}

/** Mittelwert je Zeitfenster (ms) */
export function meanBuckets(points, step) {
  const groups = new Map();
  for (const p of points) {
    const k = Math.floor(p.t / step) * step;
    const g = groups.get(k) ?? groups.set(k, { s: 0, n: 0 }).get(k);
    g.s += p.v;
    g.n += 1;
  }
  return [...groups].map(([t, g]) => ({ t: t + step / 2, v: g.s / g.n }));
}
