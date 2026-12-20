// Live-Zustände aus Home Assistant (über das Backend) und Helfer für die Seiten.
import { SvelteMap } from 'svelte/reactivity';
import { callService, Unauthorized } from '$lib/api.js';
import { session } from '$lib/session.svelte.js';
import { t } from './i18n.svelte.js';

/** entity_id → { state, attributes, last_changed, … }; reaktiv pro Eintrag */
export const states = new SvelteMap();
/** Shellys, die HA nicht erreicht, die aber direkt antworten: entity_id → { on } (Backend
 *  homedash.shelly); Schalten geht dann direkt am Gerät */
export const direct = new SvelteMap();
/** socket: Verbindung Browser↔Backend, ha: Backend↔Home Assistant */
export const link = $state({ socket: false, ha: false, loaded: false });
/** Jetzt, minütlich – für Regeln, die vom Alter eines Zustands abhängen */
export const clock = $state({ now: Date.now() });
if (typeof window !== 'undefined') setInterval(() => (clock.now = Date.now()), 60_000);
/** Meldungen fehlgeschlagener Aktionen (unten eingeblendet) */
export const toasts = $state([]);

const NONE = ['unavailable', 'unknown', undefined, null, ''];

export const entity = (id) => states.get(id);
export const st = (id) => states.get(id)?.state;
export const attr = (id, key) => states.get(id)?.attributes?.[key];
/** HA kennt den Zustand nicht, das Gerät meldet ihn direkt */
export const viaDirect = (id) => NONE.includes(st(id)) && direct.has(id);
export const isOn = (id) => st(id) === 'on' || (viaDirect(id) && direct.get(id).on);
export const isNone = (id) => NONE.includes(st(id)) && !direct.has(id);
export const name = (id) => attr(id, 'friendly_name') ?? id;
export const unit = (id) => attr(id, 'unit_of_measurement') ?? '';
export function num(id) {
  const v = parseFloat(st(id));
  return Number.isFinite(v) ? v : null;
}
/** Leistung in W, auch wenn der Sensor kW meldet (z. B. Ladeleistung von evcc) */
export function watts(id) {
  const v = num(id);
  return v != null && unit(id) === 'kW' ? v * 1000 : v;
}
export const countOn = (ids) => ids.filter((id) => isOn(id)).length;

export function toast(text) {
  const t = { id: Math.random(), text };
  toasts.push(t);
  setTimeout(() => {
    const i = toasts.findIndex((x) => x.id === t.id);
    if (i >= 0) toasts.splice(i, 1);
  }, 6000);
}

/** Aktion auslösen; Fehler landen als Meldung. Gibt true bei Erfolg zurück. */
export async function call(domain, service, entityId, data = {}) {
  if (!session.perms?.control) {
    toast(t('Nur ansehen: Schalten ist für dieses Konto nicht freigegeben.'));
    return false;
  }
  try {
    const r = await callService(domain, service, entityId, data);
    if (r?.direct) toast(t('Direkt am Shelly geschaltet – Home Assistant erreicht ihn gerade nicht.'));
    return true;
  } catch (e) {
    if (e instanceof Unauthorized) session.user = null;
    else toast(e.message);
    return false;
  }
}

/** Ein/Aus passend zur Domain der Entität. */
export function toggle(id) {
  const domain = id.split('.')[0];
  const on = isOn(id);
  if (domain === 'cover') return call('cover', on ? 'close_cover' : 'open_cover', id);
  if (['scene', 'script'].includes(domain)) return call(domain, 'turn_on', id);
  if (domain === 'button') return call('button', 'press', id);
  return call(domain, on ? 'turn_off' : 'turn_on', id);
}

let ws;
let retry;
let stopped = true;

function apply(msg) {
  if (msg.type === 'snapshot') {
    states.clear();
    for (const s of msg.states) states.set(s.entity_id, s);
    setDirect(msg.direct);
    link.ha = msg.connected;
    link.loaded = true;
  } else if (msg.type === 'state') {
    if (msg.state) states.set(msg.entity_id, msg.state);
    else states.delete(msg.entity_id);
  } else if (msg.type === 'direct') {
    setDirect(msg.states);
  } else if (msg.type === 'status') {
    link.ha = msg.connected;
  }
}

function setDirect(map) {
  direct.clear();
  for (const [id, v] of Object.entries(map ?? {})) direct.set(id, v);
}

/** Verbindet den Zustands-Stream; verbindet nach Abbruch neu (auch nach Standby am Handy). */
export function connect() {
  stopped = false;
  clearTimeout(retry);
  if (ws && ws.readyState <= 1) return;
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  ws = new WebSocket(`${proto}://${location.host}/api/ws`);
  ws.onopen = () => (link.socket = true);
  ws.onmessage = (m) => apply(JSON.parse(m.data));
  ws.onclose = (e) => {
    link.socket = false;
    if (e.code === 4401) {
      session.user = null;
      return;
    }
    if (!stopped) retry = setTimeout(connect, 2000);
  };
}

export function disconnect() {
  stopped = true;
  clearTimeout(retry);
  ws?.close();
}

if (typeof document !== 'undefined') {
  // Handy aus dem Standby: Verbindung sofort prüfen statt auf den Timer zu warten
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && !stopped) connect();
  });
}
