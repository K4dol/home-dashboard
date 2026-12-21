// Meldungsarten: Symbol je Art, Farbe nach dem Bereich der Seite, die die Meldung öffnet
// (Heizung → Energie → gelb, Kamera → blau). Gilt im Verlauf und für das Symbol am Handy
// (routes/notify-icons.json → static/sw.js).
import { ICONS } from '$lib/iconNames.js';
import * as i from './icons.js';
import { areaOf } from './pages.js';

/** Symbol je Meldungsart (Verlauf, Handy) und je Gruppe (Einstellungen) */
export const NOTIFY_ICONS = {
  eingang: i.mdiCctv,
  strom: i.mdiTransmissionTower,
  heizung: i.mdiHeatPump,
  drucker: i.mdiPrinter3d,
  tiere: i.mdiPaw,
  haushalt: i.mdiHomeHeart,
  mesh: i.mdiRadioTower,
  person: i.mdiAccount,
  vehicle: i.mdiCar,
  babykamera: i.mdiBabyFaceOutline,
  baby_cry: i.mdiEmoticonCryOutline,
  baby_motion: i.mdiMotionSensor,
  baby_person: i.mdiBabyFaceOutline,
  power: i.mdiTransmissionTowerOff,
  pv_offline: i.mdiSolarPowerVariant,
  solar_pressure: i.mdiThermometerAlert,
  heater: i.mdiFire,
  heat_pump_alarm: i.mdiHeatPump,
  print_done: i.mdiPrinter3d,
  print_problem: i.mdiPrinter3dNozzleAlert,
  cat_battery: i.mdiCat,
  tracker_battery: i.mdiBatteryAlert,
  waste: i.mdiTrashCan,
  dehumidifier: i.mdiWaterAlert,
  washer: i.mdiWashingMachine,
  lightning: i.mdiWeatherLightning,
  mesh_direct: i.mdiMessageText,
  mesh_channel: i.mdiForum,
  mesh_node: i.mdiRadioTower,
  plants: i.mdiWateringCan,
  laser_done: i.mdiLaserPointer,
  shelly: i.mdiLanDisconnect
};

/** Icon of a notification: its own icon name from the configuration, else by kind */
export const notifyIcon = (kind, icon) => (icon && ICONS[icon.replace(/^mdi:/, '')]) || NOTIFY_ICONS[kind] || i.mdiBellRing;

/** Bereich (aus pages.js) zur Adresse einer Meldung */
export function notifyArea(url) {
  try {
    return areaOf(new URL(url || '/', 'https://x').pathname);
  } catch {
    return areaOf('/');
  }
}

// Fläche wie --<bereich> in app.css (hell); fürs Handy, wo es kein CSS gibt
export const AREA_FILL = {
  zuhause: '#b9442c',
  raeume: '#7a3a72',
  energie: '#e8b923',
  kamera: '#34408a',
  geraete: '#3d7a3c',
  netzwerk: '#1f6b75',
  technik: '#3a3833'
};

/** Schrift/Symbol auf der Bereichsfarbe (wie --on-chapter) */
export const onArea = (id) => (id === 'energie' ? '#1d1604' : '#fff');
