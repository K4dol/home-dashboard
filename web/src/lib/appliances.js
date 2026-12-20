// Appliances (module "appliances"): anything that "runs" – washer, dryer, coffee machine,
// dehumidifier, pump … An appliance runs while its switch is on or its program state says so.
import { items, list } from './config.svelte.js';
import { fmt, fmtClock, fmtHours, fmtW, label } from './format.js';
import { entity, isOn, num, st } from './ha.svelte.js';
import { t } from './i18n.svelte.js';
import { ICONS, iconPath } from './iconNames.js';

// Program states of washers, dryers and dishwashers (Home Connect, SmartThings, LG, Miele …)
export const RUNNING = {
  starting: t('Startet'), running: t('Läuft'), run: t('Läuft'), washing: t('Wäscht'), rinsing: t('Spült'), spinning: t('Schleudert'),
  drying: t('Trocknet'), cooling: t('Kühlt ab'), paused: t('Pausiert'), pause: t('Pausiert'), user_paused: t('Pausiert'),
  ending: t('Endet gleich'), delay_wait: t('Startverzögerung'), delayedstart: t('Startverzögerung'), delayed_start: t('Startverzögerung')
};
export const DONE = ['finished', 'finish', 'clean', 'end', 'complete', 'completed', 'anti_wrinkle'];
const NONE = ['off', 'unknown', 'unavailable', '', undefined, null];

const slug = (s) => (s ?? '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

/** Appliances from the configuration with an anchor for the devices page */
export const appliances = () =>
  items('appliances', 'appliances').map((a, n) => ({
    ...a,
    id: slug(a.name) || `appliance-${n}`,
    path: iconPath(a.icon, ICONS['power-plug'])
  }));

const sum = (ids) => {
  const v = list(ids).map(num).filter((x) => x != null);
  return v.length ? v.reduce((s, x) => s + x, 0) : null;
};

/** State of an appliance: { running, done, paused, alert, word, sub } */
export function status(a) {
  const state = st(a.state);
  const prog = st(a.program);
  const program = !NONE.includes(prog) ? prog : null;
  const power = sum(a.power);
  const running = RUNNING[state] !== undefined || (a.switch ? isOn(a.switch) : false);
  const paused = ['paused', 'pause', 'user_paused'].includes(state);
  const done = DONE.includes(state);
  const parts = [];
  if (RUNNING[state] !== undefined) {
    parts.push(program ?? t(RUNNING[state]));
    const rest = num(a.remaining);
    const pct = num(a.progress);
    if (rest != null && !state.startsWith('delay')) parts.push(t('noch {left} · fertig {time}', { left: fmtHours(rest / 60), time: fmtClock(Date.now() + rest * 60000) }));
    if (pct != null) parts.push(`${fmt(pct, 0)} %`);
  } else if (running) {
    if (power != null) parts.push(fmtW(power));
  }
  const runtime = num(a.runtime);
  if (running && runtime != null) parts.push(t('{h} heute', { h: fmtHours(runtime) }));
  if (done) parts.push(program ?? label(state));
  return {
    running,
    done,
    paused,
    alert: !!a.alert && isOn(a.alert),
    known: !!(entity(a.switch) || entity(a.state)),
    power,
    sub: parts.join(' · ')
  };
}
