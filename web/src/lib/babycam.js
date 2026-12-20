// Baby monitor (module "babycam"): a camera in the nursery, e.g. a Reolink E1. The helper in the
// role `active` arms it: then it sits on top of the overview and the backend reports crying and
// motion (notify: in dashboard.yaml).
import { ent, opt } from './config.svelte.js';
import { entity, isOn } from './ha.svelte.js';
import * as i from './icons.js';
import { t } from './i18n.svelte.js';

const B = (role) => ent('babycam', role);
export const babyActiveId = () => B('active');
export const babyCamera = () => B('camera');
export const babyDevice = () => opt('babycam', 'device') || '';
/** go2rtc stream for live view, entity = picture through HA as fallback */
export const babyStreams = () =>
  opt('babycam', 'stream') ? [{ id: opt('babycam', 'stream'), label: t('Babyphone'), entity: babyCamera() }] : [];
export const babyTalk = () => opt('babycam', 'talk') || null;

// Detections; what the camera can't do, HA doesn't create – it drops out.
// `kind` = kind of notification in the backend (snapshots are named after it)
const DETECT = [
  { role: 'crying', kind: 'baby_cry', label: t('Geschrei'), event: t('Geschrei erkannt'), icon: i.mdiEmoticonCryOutline, tone: 'red' },
  { role: 'motion', kind: 'baby_motion', label: t('Bewegung'), event: t('Bewegung erkannt'), icon: i.mdiMotionSensor, tone: 'yellow' },
  { role: 'person', kind: 'baby_person', label: t('Person'), event: t('Person erkannt'), icon: i.mdiAccount, tone: 'blue' },
  { role: 'animal', kind: 'baby_pet', label: t('Tier'), event: t('Tier erkannt'), icon: i.mdiPaw, tone: 'purple' }
];
/** All detections with their entity: [{ id, kind, label, … }] */
export const babyKinds = () => DETECT.map((d) => ({ ...d, id: B(d.role) })).filter((d) => d.id);

export const babyActive = () => !!B('active') && isOn(B('active'));
export const babyCrying = () => isOn(B('crying'));
/** Detections that exist in HA */
export const babyDetect = () => babyKinds().filter((d) => entity(d.id));
/** Is the camera set up in HA? */
export const babyKnown = () => !!entity(babyCamera()) || babyDetect().length > 0;

// Kurze Pausen gehören zur selben Erkennung (Bewegung schaltet sekundenweise an und aus)
const MERGE_MS = 60_000;

/** Erkennungen aus dem HA-Verlauf (/api/history): [{ id, start, end }] neueste zuerst;
 *  end = null, solange sie anhält. Was beim Fensterbeginn schon an war, zählt ab dort. */
export function detections(history, ids) {
  const out = [];
  for (const id of ids) {
    let open = null;
    let last = null;
    for (const p of history[id] ?? []) {
      const t = Date.parse(p.t);
      if (p.s === 'on' && !open) {
        if (last && t - last.end < MERGE_MS) {
          open = last;
          open.end = null;
        } else {
          open = { id, start: t, end: null };
          out.push(open);
        }
      } else if (p.s !== 'on' && open) {
        open.end = t;
        last = open;
        open = null;
      }
    }
  }
  return out.sort((a, b) => b.start - a.start);
}

/** Dauer kurz: „40 s“, „3 min“, „1 h 5 min“ */
export function fmtSpan(ms) {
  const s = Math.max(1, Math.round(ms / 1000));
  if (s < 60) return `${s} s`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`;
}
