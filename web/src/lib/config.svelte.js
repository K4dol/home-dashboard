// Configuration from the backend (/api/config): which modules are on, which entity fills which
// role, the rooms. Pages never name entity ids themselves – they ask for a role:
//   ent('energy', 'pv_power')        → 'sensor.inverter_power' or undefined
//   ents('people', 'persons')        → ['person.alice', …]
//   items('energy', 'pv_strings')    → [{ name, power: [...], energy: [...] }, …]
// A missing role gives undefined/[]: the helpers in ha.svelte.js then show „–“.
import { api } from '$lib/api.js';

export const conf = $state({
  loaded: false,
  general: { title: 'Home', language: 'en', locale: '' },
  modules: {},
  pages: [],
  rooms: [],
  vacuum: [],
  live: { streams: {}, talk: [] },
  plugin_pages: [],
  services: { teslamate: false },
  demo: false
});

export async function loadConfig() {
  const c = await api('/config');
  Object.assign(conf, c, { loaded: true });
}

/** Module switched on? */
export const on = (mod) => !!conf.modules[mod];
const roles = (mod) => conf.modules[mod]?.entities ?? {};
/** Entity of a single role (or the first of a list) */
export function ent(mod, role) {
  const v = roles(mod)[role];
  return (Array.isArray(v) ? v[0] : v) || undefined;
}
/** Entities of a list role */
export function ents(mod, role) {
  const v = roles(mod)[role];
  return Array.isArray(v) ? v.filter(Boolean) : v ? [v] : [];
}
/** Entries of an item role ([{ name, icon, <field>: id | [ids] }]) */
export const items = (mod, role) => (Array.isArray(roles(mod)[role]) ? roles(mod)[role] : []);
/** Is the role filled in? */
export const has = (mod, role) => on(mod) && ents(mod, role).length > 0;
/** Option of a module (defaults come from the backend) */
export const opt = (mod, key) => conf.modules[mod]?.options?.[key];
/** One field of an item as list */
export const list = (v) => (Array.isArray(v) ? v.filter(Boolean) : v ? [v] : []);
