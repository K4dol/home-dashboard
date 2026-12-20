import { t } from './i18n.svelte.js';
// Live-Bild und Gegensprechen über go2rtc. Das Backend reicht nur die Aushandlung durch
// (/api/live/<stream>, mit Login); Bild und Ton laufen danach direkt per WebRTC (Port 8555).

const PC_CONFIG = {
  bundlePolicy: 'max-bundle',
  iceServers: [{ urls: ['stun:stun.cloudflare.com:3478', 'stun:stun.l.google.com:19302'] }]
};
// So lange darf der Aufbau dauern, dann gilt WebRTC als gescheitert (z. B. Port nicht frei)
const CONNECT_TIMEOUT_MS = 12000;

const REASONS = {
  4401: t('Nicht mehr angemeldet.'),
  4403: t('Für dieses Konto nicht freigegeben.'),
  4404: t('Diesen Stream gibt es nicht.'),
  4502: t('Der Kamera-Dienst (go2rtc) läuft nicht.')
};

/**
 * Baut eine WebRTC-Verbindung zu einem go2rtc-Stream auf.
 * onstate(state, reason): 'connecting' | 'connected' | 'failed' | 'closed'
 * Gibt eine Funktion zum Beenden zurück.
 */
function negotiate(stream, pc, onstate) {
  let done = false;
  const finish = (state, reason = '') => {
    if (done) return;
    done = true;
    clearTimeout(timer);
    onstate(state, reason);
  };
  const timer = setTimeout(() => finish('failed', t('Keine Verbindung zur Kamera (Zeitüberschreitung).')), CONNECT_TIMEOUT_MS);

  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/live/${stream}`);
  const send = (type, value) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify({ type, value }));

  pc.onicecandidate = (e) => send('webrtc/candidate', e.candidate ? e.candidate.candidate : '');
  pc.onconnectionstatechange = () => {
    const s = pc.connectionState;
    if (s === 'connected') {
      clearTimeout(timer);
      onstate('connected');
    } else if (s === 'failed' || s === 'disconnected') {
      finish('failed', t('Verbindung zur Kamera abgebrochen.'));
    }
  };

  ws.onopen = async () => {
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    send('webrtc/offer', offer.sdp);
  };
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === 'webrtc/answer') {
      pc.setRemoteDescription({ type: 'answer', sdp: msg.value }).catch(() => finish('failed', t('Kamera lehnt die Verbindung ab.')));
    } else if (msg.type === 'webrtc/candidate' && msg.value) {
      pc.addIceCandidate({ candidate: msg.value, sdpMid: '0' }).catch(() => {});
    } else if (msg.type === 'error') {
      finish('failed', t('Kamera: {value}', { value: msg.value }));
    }
  };
  // Schließt go2rtc oder das Backend die Aushandlung, endet auch Bild und Ton
  ws.onclose = (e) => finish(pc.connectionState === 'connected' ? 'closed' : 'failed', REASONS[e.code] ?? '');

  onstate('connecting');
  return () => {
    done = true;
    clearTimeout(timer);
    ws.onclose = null;
    ws.close();
    pc.close();
  };
}

/** Bild und Ton eines Streams in ein <video>. */
export function watch(stream, video, onstate) {
  const pc = new RTCPeerConnection(PC_CONFIG);
  pc.addTransceiver('video', { direction: 'recvonly' });
  pc.addTransceiver('audio', { direction: 'recvonly' });
  const media = new MediaStream();
  pc.ontrack = (e) => {
    media.addTrack(e.track);
    video.srcObject = media;
  };
  return negotiate(stream, pc, onstate);
}

/** Mikrofon geht ohne HTTPS nicht (Browser-Regel), z. B. nicht über http://<IP>:8080. */
export const canTalk = () => !!(window.isSecureContext && navigator.mediaDevices?.getUserMedia);

/**
 * Mikrofon zur Kamera schicken (Rückkanal). Fragt beim ersten Mal nach dem Mikrofon.
 * Wirft, wenn der Zugriff verweigert wird.
 */
export async function talk(stream, onstate) {
  const mic = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
  });
  const pc = new RTCPeerConnection(PC_CONFIG);
  for (const track of mic.getAudioTracks()) pc.addTransceiver(track, { direction: 'sendonly' });
  const stop = negotiate(stream, pc, onstate);
  return () => {
    stop();
    for (const track of mic.getTracks()) track.stop();
  };
}
