import { goto } from '$app/navigation';
import { api, guestLogin, Unauthorized } from '$lib/api.js';
import { initOrders } from '$lib/arrange.svelte.js';
import { setDefaultLanguage } from '$lib/i18n.svelte.js';

/**
 * perms: was der Benutzer darf (admin, control, camera, pages) – das Backend prüft es nochmal.
 * role: 'admin' | 'user' | 'guest'; guestUntil: Ende der Gast-Anmeldung (ms) oder null.
 * notice: Hinweis für die Anmeldeseite (z. B. ungültiger Gast-Code).
 */
export const session = $state({
  user: null, role: null, guestUntil: null, perms: null, checked: false, error: '', notice: ''
});

/** Name and language of the dashboard, before login (/api/brand) */
export const brand = $state({ title: '', language: '' });
export async function loadBrand() {
  try {
    Object.assign(brand, await api('/brand'));
    setDefaultLanguage(brand.language);
  } catch {
    // keeps the defaults
  }
}

/** Adresse im QR-Code: /gast/#<Code> – der Code steht im Fragment, also in keinem Server-Log. */
export const GUEST_PATH = '/guest/';
// Printed QR codes of older versions point to /gast/
const GUEST_PATHS = [GUEST_PATH, '/gast/'];
export const guestLink = (token) => `${location.origin}${GUEST_PATH}#${token}`;

/** Aufruf über den QR-Code: als Gast anmelden. Gibt true zurück, wenn es ein Gast-Link war. */
export async function redeemGuestLink() {
  if (!GUEST_PATHS.includes(location.pathname)) return false;
  const token = decodeURIComponent(location.hash.slice(1));
  // Code sofort aus Adresse und Verlauf nehmen
  await goto('/', { replaceState: true });
  if (!token) return true;
  try {
    await guestLogin(token);
    session.notice = '';
  } catch (e) {
    session.notice = e.message;
  }
  return true;
}

export async function refreshSession() {
  try {
    const me = await api('/me');
    session.perms = { admin: me.admin, control: me.control, camera: me.camera, pages: me.pages };
    session.role = me.role;
    initOrders(me.layout, me.role);
    session.guestUntil = me.guest_until ? me.guest_until * 1000 : null;
    session.user = me.user;
    session.error = '';
  } catch (e) {
    session.user = null;
    // Nur ein 401 heißt „nicht angemeldet“; alles andere ist eine Störung, kein Login-Fall
    session.error = e instanceof Unauthorized ? '' : e.message;
  } finally {
    session.checked = true;
  }
}

/** Wrapper für Seiten: bei 401 zurück zum Login statt Fehlermeldung. */
export async function load(path, options) {
  try {
    return await api(path, options);
  } catch (e) {
    if (e instanceof Unauthorized) session.user = null;
    throw e;
  }
}
