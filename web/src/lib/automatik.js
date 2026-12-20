// Automatik für Licht, Wecklicht und Rollos: Die Logik läuft in Home Assistant
// (custom_templates/automatik.jinja und die Automationen „Lichtautomatik …“, „Wecklicht“,
// „Rolloautomatik“). Hier steht nur, wie das Dashboard erklärt, was gerade passiert.
import { attr, call, isNone, isOn, num, st } from '$lib/ha.svelte.js';
import { fmt, fmtWeekday } from '$lib/format.js';
import { ent } from '$lib/config.svelte.js';
import { t } from '$lib/i18n.svelte.js';

// Roles of the module "automation" (homedash.modules)
const A = (role) => ent('automation', role);

/** Phasen, in denen die Automatik Licht schaltet und nachführt */
export const ACTIVE = ['morgen', 'abend', 'abend_tv', 'tv'];
export const phase = () => st(A('light_phase'));
export const lightAuto = () => ACTIVE.includes(phase());

// Schwellen wie in automatik.jinja und den Template-Helfern
export const HELL_AB = 2000;
/** Drinnen (Display Wohnzimmer): dunkel bis 60 lx, wieder hell ab 150 lx; dann mindestens 50 % */
export const DRINNEN_DUNKEL = 60;
export const DRINNEN_HELL = 150;
export const DUNKEL_MIN = 50;
/** Fernsehlicht (Fernsehen ohne Essen und Kochen), höchstens so hell (%) */
export const TV_HELL = 10;
/** Fernsehlicht: feste Helligkeit (%) für Balken und TV Licht statt der Zielhelligkeit */
export const TV_BALKEN = 6;
export const TV_LICHT = 70;
export const SCHATTEN_TEMP = 15;
export const SCHATTEN_LUX = 35000;
export const BOEN = 40;

const WERKTAG = () => A('wake_workday');
const WOCHENENDE = () => A('wake_weekend');
const workToday = () => isOn(A('workday_today'));

/** "06:00:00" → Minuten seit Mitternacht */
export const minutesOf = (t) => {
  const [h, m] = (t ?? '').split(':').map(Number);
  return Number.isFinite(h) && Number.isFinite(m) ? h * 60 + m : null;
};
/** Minuten → "05:45" */
export const hhmm = (m) => {
  const v = ((m % 1440) + 1440) % 1440;
  return `${String(Math.floor(v / 60)).padStart(2, '0')}:${String(v % 60).padStart(2, '0')}`;
};
const nowMin = (now) => now.getHours() * 60 + now.getMinutes();

/** Der nächste Morgen, an dem Wecklicht und Morgenrampe laufen könnten */
export function nextMorning(now) {
  const todayWork = workToday();
  const today = minutesOf(st(todayWork ? WERKTAG() : WOCHENENDE()));
  if (today != null && nowMin(now) < today - 15) {
    return { day: t('heute'), work: todayWork, wake: today, date: now };
  }
  const tomorrow = new Date(now.getTime() + 86400000);
  const work = isOn(A('workday_tomorrow'));
  return { day: t('morgen'), work, wake: minutesOf(st(work ? WERKTAG() : WOCHENENDE())), date: tomorrow };
}

/** Wecken: Kurzwort, Ton und Satz */
export function wakeStatus(now) {
  const lamp = A('wake_lamp');
  const run = st(A('wake_script')) === 'on' && isOn(lamp);
  if (run) {
    const pct = Math.round(((attr(lamp, 'brightness') ?? 0) / 255) * 100);
    return { running: true, word: t('Läuft'), tone: 'amber', text: t('Sonnenaufgang · {pct} %', { pct }) };
  }
  const m = nextMorning(now);
  const when = `${m.day} ${fmtWeekday(m.date)}`;
  if (isOn(A('sleep_in'))) {
    return { word: t('Ausschlafen'), tone: 'blue', text: t('{when}: kein Wecklicht, Morgenrampe läuft', { when }) };
  }
  if (!isOn(A('wake_light'))) {
    return { word: t('Aus'), tone: 'off', text: t('Wecklicht aus') };
  }
  if (!m.work && !isOn(A('wake_light_weekend'))) {
    return { word: t('Frei'), tone: 'off', text: t('{when}: kein Wecklicht (Wochenende/Feiertag)', { when }) };
  }
  if (m.wake == null) return { word: '–', tone: 'off', text: t('Weckzeit unbekannt') };
  return { word: hhmm(m.wake), tone: 'amber', text: t('{when} · Licht ab {time}', { when, time: hhmm(m.wake - 15) }) };
}

const VORZEITIG = () => A('lights_off_early');
/** Nacht nur, weil „Alle Lichter aus“ sie vorgezogen hat (wie licht_phase in automatik.jinja):
 *  „Weiter“ setzt den Zeitpunkt auf 0, dann stellt „Lichtautomatik Phasen“ das Licht der Phase her */
export function earlyNight(now) {
  if (phase() !== 'nacht') return false;
  const frueh = attr(VORZEITIG(), 'timestamp');
  const ramp = minutesOf(st(workToday() ? WERKTAG() : WOCHENENDE()));
  const off = minutesOf(st(A('lights_off_at')));
  if (!frueh || ramp == null || off == null) return false;
  const day = new Date(now).setHours(0, 0, 0, 0);
  const start = day + (ramp - 10) * 60000;
  const t = now.getTime();
  return t >= start && t < day + off * 60000 && frueh * 1000 >= start;
}
export const resumeNight = () => call('input_datetime', 'set_datetime', VORZEITIG(), { timestamp: 0 });

/** Nächste feste Grenze (beendet eine Pause): Rampe, 18:00, 20:00, Licht aus */
function nextBoundary(now) {
  const n = nowMin(now);
  const ramp = (minutesOf(st(workToday() ? WERKTAG() : WOCHENENDE())) ?? 360) - 10;
  const off = minutesOf(st(A('lights_off_at'))) ?? 1410;
  const later = [ramp, 18 * 60, 20 * 60, off].filter((m) => m > n).sort((a, b) => a - b);
  return later.length ? later[0] : nextMorning(now).wake - 10;
}

/** Außenhelligkeit als Text; ohne Station wird nach Sonnenstand gerechnet */
export function luxText() {
  const lux = num(A('outdoor_light'));
  const innen = num(A('indoor_light'));
  const out = lux == null ? t('Wetterstation offline · nach Sonnenstand') : t('Draußen {lux} lx', { lux: fmt(lux, 0) });
  return innen == null ? out : t('{out} · {a}', { out, a: t('drinnen {lux} lx', { lux: fmt(innen, 0) }) });
}

/** Licht nur an, weil es drinnen zu dunkel ist (draußen wäre es hell genug) */
const nurDrinnenDunkel = () => isOn(A('bright_outside')) && isOn(A('dark_inside'));

/** Licht: Kurzwort, Ton und Satz */
export function lightStatus(now) {
  const p = phase();
  const bri = num(A('light_brightness'));
  const k = num(A('light_color_temp'));
  const level = `${fmt(bri, 0)} % · ${fmt(k, 0)} K`;
  const off = (st(A('lights_off_at')) ?? '').slice(0, 5);
  const ramp = minutesOf(st(workToday() ? WERKTAG() : WOCHENENDE()));
  switch (p) {
    case 'aus': return { word: t('Aus'), tone: 'off', text: t('Automatik aus · Licht nur von Hand') };
    case 'abwesend': return { word: t('Weg'), tone: 'off', text: t('Niemand zuhause · Automatik wartet') };
    case 'pause': return { word: t('Pause'), tone: 'yellow', text: t('Licht von Hand geschaltet · weiter um {time}', { time: hhmm(nextBoundary(now)) }) };
    case 'nacht': {
      const m = nextMorning(now);
      const ramp = t('Morgenrampe {day} ab {time}', { day: m.day, time: hhmm(m.wake - 10) });
      return { word: t('Nacht'), tone: 'off', text: earlyNight(now) ? `${t('Alle Lichter aus')} · ${ramp}` : ramp };
    }
    case 'tag': return { word: t('Tag'), tone: 'off', text: t('Tageslicht reicht · Licht an, sobald es dunkel wird') };
    case 'morgen': {
      const rising = ramp != null && nowMin(now) < ramp + 20;
      const follow = nurDrinnenDunkel() ? t('drinnen zu dunkel') : t('folgt dem Tageslicht');
      return { word: t('Morgen'), tone: 'amber', text: t('{level} · {a}', { level, a: rising ? t('steigt bis {time}', { time: hhmm(ramp + 20) }) : follow }) };
    }
    case 'abend': return { word: t('Abend'), tone: 'amber', text: `${level} · ${nurDrinnenDunkel() ? t('drinnen zu dunkel') : t('TV ab 18:00')}` };
    case 'abend_tv': return { word: t('Abend'), tone: 'amber', text: `${level} · ${t('ab 20:00 nur TV und Entspannen')}` };
    case 'tv': return { word: 'TV', tone: 'amber', text: t('{level} · {a}', { level, a: t('aus um {time}', { time: off }) }) };
    default: return { word: '–', tone: 'off', text: t('Noch kein Zustand aus Home Assistant') };
  }
}

/** Rollos: Kurzwort, Ton und Satz mit dem Grund */
export function blindStatus() {
  const stand = st(A('blind_position'));
  const temp = num(A('temperature'));
  const lux = num(A('outdoor_light'));
  const rain = num(A('rain_rate'));
  const gust = num(A('wind_gust'));
  if (!isOn(A('blind_auto'))) return { word: t('Aus'), tone: 'off', text: t('Automatik aus · Rollos nur von Hand') };
  if (isOn(A('blind_guard'))) {
    const why = rain > 0 ? t('Regen {v} mm/h', { v: fmt(rain, 1) })
      : gust >= BOEN ? t('Böen {v} km/h', { v: fmt(gust, 0) })
      : isNone(A('wind_gust')) ? t('Wetterstation offline')
      : t('Regen oder Wind vor Kurzem, 30 min Sperre');
    return { word: t('Schutz'), tone: 'blue', text: `${t('Hoch')} · ${why}` };
  }
  const zu = stand === 'zu';
  if (isOn(A('blind_pause'))) {
    return { word: t('Pause'), tone: 'yellow', text: `${zu ? t('Zu') : t('Offen')} · ${t('von Hand gefahren, Automatik ab 04:00')}` };
  }
  if (zu) return { word: t('Zu'), tone: 'amber', text: t('Beschattung · {v} °C und Sonne', { v: fmt(temp, 0) }) };
  if (st('sun.sun') === 'below_horizon') return { word: t('Offen'), tone: 'off', text: t('Nacht') };
  if (temp != null && temp < SCHATTEN_TEMP) {
    return { word: t('Offen'), tone: 'off', text: t('Beschattung erst ab {min} °C (jetzt {v} °C)', { min: SCHATTEN_TEMP, v: fmt(temp, 1) }) };
  }
  if (lux == null) return { word: t('Offen'), tone: 'off', text: t('Ohne Wetterstation keine Beschattung') };
  if (lux < SCHATTEN_LUX) return { word: t('Offen'), tone: 'off', text: t('Zu wenig Sonne ({v} lx)', { v: fmt(lux, 0) }) };
  return { word: t('Offen'), tone: 'amber', text: t('Sonne kräftig · Beschattung in wenigen Minuten') };
}

/** Reihenfolge der Zeilen nach Tageszeit; Regen-/Windschutz rückt nach oben */
export function order(now) {
  const h = now.getHours();
  let rows = h >= 4 && h < 12 ? ['licht', 'rollos', 'wecken']
    : h >= 12 && h < 17 ? ['rollos', 'licht', 'wecken']
    : h >= 17 && h < 20 ? ['licht', 'wecken', 'rollos']
    : ['wecken', 'licht', 'rollos'];
  if (isOn(A('blind_guard')) && !isNone(A('wind_gust'))) {
    rows = ['rollos', ...rows.filter((r) => r !== 'rollos')];
  }
  return rows;
}
