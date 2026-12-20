// Eigene Reihenfolge der Karten je Seite. Mit Konto liegt sie am Server und gilt auf jedem Gerät,
// Gäste behalten sie nur in diesem Browser (localStorage).
import { api } from '$lib/api.js';
import { toast } from '$lib/ha.svelte.js';
import { t } from '$lib/i18n.svelte.js';

const KEY = 'zuhause-anordnung';
const SAVE_DELAY = 700;

/** page: Seite mit anordenbaren Karten (oder null), editing: Anordnen läuft, orders: Seite → Schlüssel */
export const arrange = $state({ page: null, editing: false, orders: {}, guest: false });

function local() {
  try {
    return JSON.parse(localStorage.getItem(KEY)) ?? {};
  } catch {
    return {};
  }
}

/** Nach dem Laden der Session: gespeicherte Reihenfolgen übernehmen. */
export function initOrders(fromServer, role) {
  arrange.guest = role === 'guest';
  arrange.orders = arrange.guest ? local() : (fromServer ?? {});
}

const timers = {};

/** Neue Reihenfolge (null = Grundordnung) sofort zeigen, kurz danach speichern. */
export function setOrder(page, order) {
  if (order) arrange.orders[page] = order;
  else delete arrange.orders[page];
  clearTimeout(timers[page]);
  timers[page] = setTimeout(() => persist(page), SAVE_DELAY);
}

async function persist(page) {
  const order = arrange.orders[page];
  if (arrange.guest) {
    try {
      localStorage.setItem(KEY, JSON.stringify(arrange.orders));
    } catch {
      // ohne Speicher gilt die Anordnung nur bis zum Neuladen
    }
    return;
  }
  const path = `/me/layout/${page}`;
  try {
    if (order) await api(path, { method: 'PUT', body: JSON.stringify({ order: $state.snapshot(order) }) });
    else await api(path, { method: 'DELETE' });
  } catch (e) {
    toast(t('Anordnung nicht gespeichert: {message}', { message: e.message }));
  }
}

/**
 * Gespeicherte Reihenfolge mit den Karten der Seite abgleichen: Weggefallene fallen raus, neue
 * Karten kommen hinter ihren Vorgänger aus der Grundordnung.
 */
export function merge(saved = [], defaults) {
  const known = new Set(defaults);
  const out = saved.filter((k) => known.has(k));
  defaults.forEach((k, i) => {
    if (out.includes(k)) return;
    const prev = defaults.slice(0, i).findLast((p) => out.includes(p));
    out.splice(prev ? out.indexOf(prev) + 1 : 0, 0, k);
  });
  return out;
}

/** Liste in der Reihenfolge des Benutzers (z. B. Sprungleisten passend zu den Karten). */
export function inOrder(page, list, keyOf) {
  const keys = merge(arrange.orders[page], list.map(keyOf));
  return keys.map((k) => list.find((x) => keyOf(x) === k));
}
