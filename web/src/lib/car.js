// Auto-Statistik aus TeslaMate (Backend /api/car): Monate, Strecken, Zustände
import { api } from '$lib/api.js';
import { t } from './i18n.svelte.js';

export const carOverview = () => api('/car');
export const carVisited = (days) => api(`/car/visited?days=${days}`);

/** „2026-10“ → Monatsmitte (ms), damit Säulen mittig im Monat stehen */
export function monthMid(m) {
  const [y, mo] = m.split('-').map(Number);
  return new Date(y, mo - 1, 15, 12).getTime();
}

/** Achsenbereich vom ersten bis zum Ende des letzten Monats */
export function monthRange(months) {
  if (!months.length) return { start: null, end: null };
  const [y0, m0] = months[0].month.split('-').map(Number);
  const [y1, m1] = months.at(-1).month.split('-').map(Number);
  return { start: new Date(y0, m0 - 1, 1).getTime(), end: new Date(y1, m1, 1).getTime() };
}

/** Linien vom Backend ([lat0, lng0, Δlat, Δlng, …] in 1/grid Grad) → [[lat, lng], …] je Linie */
export function decodeLines(lines, grid) {
  return lines.map((l) => {
    const out = [];
    let la = 0;
    let lo = 0;
    for (let k = 0; k < l.length; k += 2) {
      la += l[k];
      lo += l[k + 1];
      out.push([la / grid, lo / grid]);
    }
    return out;
  });
}

export const STATES = {
  driving: { text: t('Fährt'), tone: 'green' },
  charging: { text: t('Lädt'), tone: 'green' },
  online: { text: t('Wach'), tone: 'blue' },
  asleep: { text: t('Schläft'), tone: 'off' },
  offline: { text: 'Offline', tone: 'off' },
  updating: { text: 'Update', tone: 'purple' }
};
