// Pflanzen: Gießen im Verlauf der Bodenfeuchte erkennen. Stündliche Mittelwerte aus der
// HA-Statistik; ein Sprung nach oben um mindestens RISE Punkte innerhalb von 3 Stunden zählt als
// Gießen (oder kräftiger Regen, falls die Pflanze draußen steht).

export const RISE = 8;
const LOOKBACK = 3;
// Danach so viele Stunden nicht nochmal zählen (das Wasser zieht nach und nach ein)
const GAP = 6;

/** points: [{ t, v }] stündlich, aufsteigend → [{ t, before, after }] */
export function waterings(points, rise = RISE) {
  const out = [];
  for (let i = 1; i < points.length; i++) {
    const before = Math.min(...points.slice(Math.max(0, i - LOOKBACK), i).map((p) => p.v));
    if (points[i].v - before < rise) continue;
    const after = Math.max(...points.slice(i, i + LOOKBACK + 1).map((p) => p.v));
    out.push({ t: points[i].t, before, after });
    i += GAP;
  }
  return out;
}

/** Vorschlag für die Schwelle: der mittlere Wert kurz vor dem Gießen, ab zwei Gießrunden */
export function suggestion(found) {
  if (found.length < 2) return null;
  const vs = found.map((w) => w.before).sort((a, b) => a - b);
  const mid = vs.length >> 1;
  const median = vs.length % 2 ? vs[mid] : (vs[mid - 1] + vs[mid]) / 2;
  return Math.max(1, Math.round(median));
}
