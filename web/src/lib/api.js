import { t, tMsg } from '$lib/i18n.svelte.js';

export class Unauthorized extends Error {}

/** Keine Antwort vom Dashboard-Dienst: kein Netz, Dienst gestoppt oder der Proxy erreicht ihn nicht. */
export class Unreachable extends Error {
  constructor() {
    super(t('Server nicht erreichbar. Verbindung prüfen und erneut versuchen.'));
  }
}

/** Der Server hat geantwortet, aber abgelehnt; `message` ist ein Satz für die Anzeige. */
export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

const PROXY_WITHOUT_BACKEND = [502, 503, 504];

function sentence(status, detail) {
  if (status === 429) return t('Zu viele Anfragen – bitte eine Minute warten.');
  if (status >= 500) return t('Der Server meldet einen Fehler ({status}). Bitte in ein paar Sekunden erneut versuchen.', { status });
  // 4xx: Die Begründung des Servers ist schon ein deutscher Satz (z. B. „Topf reicht nicht“)
  return detail ? String(detail).split('; ').map(tMsg).join('; ') : t('Anfrage abgelehnt ({status}).', { status });
}

export async function api(path, options = {}) {
  let res;
  try {
    res = await fetch(`/api${path}`, {
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      ...options
    });
  } catch {
    throw new Unreachable();
  }
  if (res.status === 401) throw new Unauthorized();
  if (PROXY_WITHOUT_BACKEND.includes(res.status)) throw new Unreachable();
  if (!res.ok) {
    let detail = '';
    try {
      const parsed = (await res.json()).detail;
      if (typeof parsed === 'string') detail = parsed;
    } catch {
      // keine JSON-Antwort – dann zählt nur der Status
    }
    throw new ApiError(res.status, sentence(res.status, detail));
  }
  return res.json();
}

export const login = (username, password) =>
  api('/login', { method: 'POST', body: JSON.stringify({ username, password }) });

export const logout = () => api('/logout', { method: 'POST' });

/** Anmeldung als Gast mit dem Code aus dem QR-Code */
export const guestLogin = (token) => api('/guest/login', { method: 'POST', body: JSON.stringify({ token }) });

/** Aktion in Home Assistant auslösen; das Backend prüft die Freigabe. */
export const callService = (domain, service, entity_id, data = {}) =>
  api('/call', { method: 'POST', body: JSON.stringify({ domain, service, entity_id, data }) });

// ---- Einstellungen ---------------------------------------------------------------------------

const json = (method, body) => ({ method, body: JSON.stringify(body) });

export const changeOwnPassword = (current, password) => api('/me/password', json('POST', { current, password }));
export const listUsers = () => api('/users');
export const createUser = (user) => api('/users', json('POST', user));
export const updateUser = (name, perms) => api(`/users/${encodeURIComponent(name)}`, json('PUT', perms));
export const resetPassword = (name, password) =>
  api(`/users/${encodeURIComponent(name)}/password`, json('PUT', { password }));
export const deleteUser = (name) => api(`/users/${encodeURIComponent(name)}`, { method: 'DELETE' });

export const getGuest = () => api('/guest');
export const updateGuest = (settings) => api('/guest', json('PUT', settings));
export const rotateGuest = () => api('/guest/rotate', { method: 'POST' });

/** Verschickte Meldungen eines Tages (YYYY-MM-DD), neueste zuerst; nur erlaubte Arten */
export const getNotifyHistory = (day) => api(`/push/history?day=${day}`);
/** Journal eines Dienstes im LXC (nur Admins) */
export const getLogs = ({ unit, level, quiet, q, limit = 300 }) =>
  api(`/logs?${new URLSearchParams({ unit, level, quiet, q, limit })}`);

export const listWatches = () => api('/watch/devices');
export const confirmWatch = (code, name) => api('/watch/pair/confirm', json('POST', { code, name }));
export const removeWatch = (id) => api(`/watch/devices/${encodeURIComponent(id)}`, { method: 'DELETE' });
