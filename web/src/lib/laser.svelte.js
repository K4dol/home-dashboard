// Laser (module "laser"): GRBL status from the backend (/api/laser). Polled while a page shows it
// (devices page, "Running now" on the overview); several watchers share one timer.
import { on } from './config.svelte.js';
import { fmt, fmtClock, fmtHours } from './format.js';
import { t } from './i18n.svelte.js';
import { load, session } from './session.svelte.js';

const EVERY_MS = 10000;

export const laser = $state({ data: null, error: '' });

let watchers = 0;
let timer = null;

async function refresh() {
  if (document.hidden) return;
  try {
    laser.data = await load('/laser');
    laser.error = '';
  } catch (e) {
    laser.error = e.message;
  }
}

/** Use inside $effect: starts polling and returns the cleanup. */
export function watchLaser() {
  if (!on('laser') || !session.perms?.pages?.includes('devices')) return () => {};
  if (watchers++ === 0) {
    refresh();
    timer = setInterval(refresh, EVERY_MS);
  }
  return () => {
    if (--watchers === 0) clearInterval(timer);
  };
}

// GRBL states → words
const STATES = () => ({
  Idle: t('Bereit'), Run: t('Läuft'), Hold: t('Pausiert'), Door: t('Deckel offen'), Alarm: t('Alarm'),
  Home: t('Referenzfahrt'), Jog: t('Verfährt'), Check: t('Prüflauf'), Sleep: t('Ruht')
});

/** { running, paused, tone, word, sub, progress } of a /api/laser snapshot */
export function laserStatus(d) {
  if (!d) return { running: false, paused: false, tone: 'off', word: '–', sub: '', progress: null };
  const job = d.job;
  const parts = [];
  if (job) {
    if (job.progress != null) parts.push(`${fmt(job.progress, 0)} %`);
    if (job.remaining_s != null && !job.paused) {
      parts.push(t('noch {left} · fertig {time}', { left: fmtHours(job.remaining_s / 3600), time: fmtClock(job.end) }));
    } else {
      parts.push(t('seit {time}', { time: fmtClock(job.start) }));
    }
    return {
      running: true,
      paused: job.paused,
      tone: job.paused ? 'yellow' : 'purple',
      word: job.paused ? (STATES()[d.state] ?? t('Pausiert')) : t('Läuft'),
      sub: parts.join(' · '),
      progress: job.progress
    };
  }
  const last = d.last;
  if (last) {
    const time = fmtClock(last.end);
    parts.push(last.done ? t('Fertig um {time}', { time }) : last.alarm ? t('Abgebrochen um {time} (Alarm)', { time }) : t('Unterbrochen um {time}', { time }));
  }
  if (!d.online) return { running: false, paused: false, tone: 'off', word: t('Aus'), sub: parts.join(' · '), progress: null };
  return {
    running: false,
    paused: false,
    tone: d.state === 'Alarm' ? 'red' : last?.done ? 'green' : 'off',
    word: STATES()[d.state] ?? d.state ?? '–',
    sub: parts.join(' · '),
    progress: null
  };
}
