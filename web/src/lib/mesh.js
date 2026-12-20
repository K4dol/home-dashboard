// MeshCore (Backend /api/mesh): Heltec im WLAN, eigener Repeater, Kontakte und Nachrichten
import { api } from '$lib/api.js';
import { fmt } from '$lib/format.js';
import * as i from '$lib/icons.js';
import { t } from './i18n.svelte.js';

export const meshOverview = (hours) => api(`/mesh?hours=${hours}`);
export const sendMesh = (to, text) => api('/mesh/send', { method: 'POST', body: JSON.stringify({ to, text }) });
export const refreshRepeater = () => api('/mesh/repeater/refresh', { method: 'POST' });
export const addChannel = (name, key) =>
  api('/mesh/channels', { method: 'POST', body: JSON.stringify({ name, key: key || null }) });
export const removeChannel = (idx) => api(`/mesh/channels/${idx}`, { method: 'DELETE' });

/** Wie im Backend: Kanalname höchstens 31 Byte, Schlüssel 32 Hex-Zeichen */
export const MAX_CHANNEL_NAME_BYTES = 31;
export const isChannelKey = (s) => /^[0-9a-fA-F]{32}$/.test(s);

/** Wie im Backend: höchstens so viele Byte Text, im Kanal mit „Name: “ davor */
export const MAX_TEXT_BYTES = 150;
export const textBytes = (s) => new TextEncoder().encode(s).length;

export const NODE_TYPES = {
  chat: { label: t('Knoten'), icon: i.mdiCellphone },
  repeater: { label: 'Repeater', icon: i.mdiRadioTower },
  room: { label: t('Raum-Server'), icon: i.mdiAccountGroup },
  sensor: { label: 'Sensor', icon: i.mdiLeak }
};

/** Weg zum Knoten: „direkt“, „2 Hops“; ohne bekannten Weg Flood */
export const fmtHops = (h) => (h == null ? 'Flood' : h === 0 ? 'direkt' : `${h} ${h === 1 ? 'Hop' : 'Hops'}`);

export const fmtSnr = (v) => (v == null ? '–' : `${fmt(v, 2)} dB`);
export const fmtDbm = (v) => (v == null ? '–' : `${fmt(v, 0)} dBm`);

/** LoRa-SNR: über 0 dB gut, bis −10 dB brauchbar, darunter am Rand */
export const snrTone = (v) => (v == null ? 'neutral' : v >= 0 ? 'green' : v >= -10 ? 'yellow' : 'red');

/** Funk-Einstellungen in einer Zeile: „869,618 MHz · BW 62,5 kHz · SF8 · CR 4/8 · 22 dBm“ */
export function fmtRadio(n) {
  if (!n?.freq) return null;
  return [`${fmt(n.freq, 3)} MHz`, `BW ${fmt(n.bw, 1)} kHz`, `SF${n.sf}`, `CR 4/${n.cr}`, n.tx_power != null && `${n.tx_power} dBm`]
    .filter(Boolean)
    .join(' · ');
}

/** Testpaket über den eigenen Repeater zum Nachbarn und zurück (Antwort nach bis zu einer Minute) */
export const traceNeighbour = (prefix) => api('/mesh/trace', { method: 'POST', body: JSON.stringify({ prefix }) });
