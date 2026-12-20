// Meldungen aufs Gerät (Web-Push). Am iPhone nur aus der Web-App auf dem Home-Bildschirm.
import { api } from '$lib/api.js';
import { t } from './i18n.svelte.js';

const json = (body) => ({ method: 'POST', body: JSON.stringify(body) });

/** 'ok' | 'ios-install' (iPhone: erst zum Home-Bildschirm) | 'insecure' (kein HTTPS) | 'unsupported' */
export function pushSupport() {
  if (!window.isSecureContext) return 'insecure';
  const ios = /iP(hone|ad|od)/.test(navigator.userAgent);
  const standalone = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  if (!('serviceWorker' in navigator) || !('PushManager' in window)) return ios && !standalone ? 'ios-install' : 'unsupported';
  return 'ok';
}

export async function registerWorker() {
  if (!('serviceWorker' in navigator) || !window.isSecureContext) return null;
  return navigator.serviceWorker.register('/sw.js');
}

async function subscription() {
  const reg = await navigator.serviceWorker.ready;
  return reg.pushManager.getSubscription();
}

function keyBytes(b64) {
  const s = atob(b64.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (b64.length % 4)) % 4));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}

/** Was dieses Gerät bekommt: { events: ['person', …] } und die möglichen Meldungen */
export async function pushState() {
  const info = await api('/push');
  const sub = await subscription();
  const own = sub ? await api('/push/device/state', json({ endpoint: sub.endpoint })) : { events: [] };
  return { available: info.events, events: own.events };
}

/** Meldungen für dieses Gerät setzen; leere Liste = keine mehr. Fragt beim ersten Mal nach. */
export async function setPushEvents(events) {
  let sub = await subscription();
  if (!events.length) {
    if (sub) {
      await api('/push/device', json({ sub: sub.toJSON(), events: [] }));
      await sub.unsubscribe();
    }
    return [];
  }
  if (!sub) {
    if ((await Notification.requestPermission()) !== 'granted') {
      throw new Error(t('Meldungen sind für diese Seite im Browser blockiert.'));
    }
    const { key } = await api('/push');
    const reg = await navigator.serviceWorker.ready;
    sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
  }
  const r = await api('/push/device', json({ sub: sub.toJSON(), events }));
  return r.events;
}

export async function sendTestPush() {
  const sub = await subscription();
  if (!sub) throw new Error(t('Dieses Gerät bekommt noch keine Meldungen.'));
  await api('/push/test', json({ endpoint: sub.endpoint }));
}
