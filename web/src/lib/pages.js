// Pages of the dashboard. `key` is the name for the permissions (backend: homedash.auth.PAGES),
// `label` the name in the permissions and the tab, `title` (if different) above the page.
// Every page belongs to one area; areas sit at the bottom on phones, inside an area tabs switch
// pages. A page only shows when one of its modules is on (backend: homedash.modules) – the
// backend sends the list as conf.pages.
import * as i from '$lib/icons.js';
import { conf } from '$lib/config.svelte.js';
import { t } from '$lib/i18n.svelte.js';
import { roomTabs } from '$lib/rooms.js';
import { plugins } from '$lib/plugins.js';

export const pages = [
  { key: 'overview', href: '/', label: t('Übersicht'), icon: i.mdiViewDashboard },
  { key: 'rooms', href: '/rooms/', label: t('Räume'), icon: i.mdiFloorPlan },
  { key: 'energy', href: '/energy/', label: t('Energie'), title: t('Strom & PV'), short: t('Strom'), icon: i.mdiTransmissionTower },
  { key: 'camera', href: '/camera/', label: t('Kamera'), icon: i.mdiCctv },
  { key: 'babycam', href: '/babycam/', label: t('Babyphone'), short: 'Baby', icon: i.mdiBabyFaceOutline },
  { key: 'heating', href: '/heating/', label: t('Heizung'), icon: i.mdiHeatPump },
  { key: 'car', href: '/car/', label: t('Auto'), icon: i.mdiCarElectric },
  { key: 'devices', href: '/devices/', label: t('Geräte'), icon: i.mdiRobotVacuum },
  { key: 'weather', href: '/weather/', label: t('Wetter'), icon: i.mdiWeatherPartlyCloudy },
  { key: 'pets', href: '/pets/', label: t('Tiere'), icon: i.mdiPaw },
  { key: 'plants', href: '/plants/', label: t('Pflanzen'), icon: i.mdiSprout },
  { key: 'server', href: '/server/', label: 'Server', icon: i.mdiServer },
  { key: 'network', href: '/network/', label: t('Netzwerk'), short: t('Netz'), icon: i.mdiLan },
  { key: 'mesh', href: '/mesh/', label: 'Mesh', icon: i.mdiRadioTower }
];

/** Plugin pages (web/src/plugins/): { key, href: /x/<key>/, label, icon, area } */
const pluginPages = () =>
  plugins
    .filter((p) => p.page && conf.plugin_pages.includes(p.page.key))
    .map((p) => ({ ...p.page, href: `/x/${p.page.key}/`, plugin: true }));

/** Pages that are switched on (modules, plugins) – for permissions and summaries */
export const shownPages = () => [...pages.filter((p) => p.key === 'overview' || conf.pages.includes(p.key)), ...pluginPages()];

/** Reachable for everyone, without a permission of its own */
export const settings = { key: null, href: '/settings/', label: t('Einstellungen'), icon: i.mdiCog };
/** Setup editor (admins), shown under Settings */
export const setupPage = { key: null, href: '/settings/setup/', label: t('Einrichtung'), icon: i.mdiFileCogOutline };

/** Tabs in the area Rooms (rooms.js); all need the permission `rooms`. */
export const roomPages = () =>
  roomTabs().map((tab) => ({ key: 'rooms', href: `/rooms/${tab.id}/`, label: tab.name, raw: true, icon: tab.path }));

const page = (key) => pages.find((p) => p.key === key);

// Areas: colour from app.css (--<id>, --<id>-ink); icon = stroke path in the 24 grid
const AREAS = [
  { id: 'zuhause', label: t('Zuhause'), icon: 'M3 11.5 12 4l9 7.5M5.5 9.5V20h13V9.5M10 20v-5h4v5', pages: () => [page('overview')] },
  {
    id: 'raeume',
    label: t('Räume'),
    icon: 'M4 4h16v16H4zM11 4v6M11 14v6M11 12h2.5M16.5 12H20',
    pages: () => [...roomPages()]
  },
  {
    id: 'energie',
    label: t('Energie'),
    icon: 'M13.5 3 5 13.5h6.5L10.5 21 19 10.5h-6.5z',
    pages: () => [page('energy'), page('heating'), page('car')]
  },
  {
    id: 'kamera',
    label: t('Kamera'),
    icon: 'M3 7.5h12v9H3zM15 10.5l6-3v9l-6-3M6.5 11h.01',
    pages: () => [page('camera'), page('babycam')]
  },
  {
    id: 'geraete',
    label: t('Geräte'),
    icon: 'M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4',
    pages: () => [page('devices'), page('weather'), page('pets'), page('plants')]
  },
  {
    id: 'netzwerk',
    label: t('Netzwerk'),
    icon: 'M9.5 3h5v4.5h-5zM12 7.5V12M5 16.5V12h14v4.5M2.5 16.5h5V21h-5zM16.5 16.5h5V21h-5z',
    pages: () => [page('server'), page('network'), page('mesh')]
  },
  { id: 'technik', label: t('Einstellungen'), hidden: true, pages: () => [settings] }
];

/** Areas with their pages; plugin pages join the area they name (default: Geräte) */
export function areas() {
  const extra = pluginPages();
  return AREAS.map((a) => ({
    ...a,
    pages: [...a.pages(), ...extra.filter((p) => (p.area ?? 'geraete') === a.id)]
  }));
}

/** Is the page switched on (module) and may the user see it? Camera pages need the camera right. */
export function pageAllowed(perms, p) {
  if (!p.key) return true;
  if (p.key !== 'overview' && !p.plugin && !conf.pages.includes(p.key)) return false;
  if ((p.key === 'camera' || p.key === 'babycam') && !perms.camera) return false;
  return perms.pages.includes(p.key);
}

/** Areas with the pages the user may see; empty areas drop out. */
export function allowedAreas(perms) {
  return areas()
    .map((a) => ({ ...a, pages: a.pages.filter((p) => pageAllowed(perms, p)) }))
    .filter((a) => a.pages.length);
}

const slash = (path) => (path.endsWith('/') ? path : `${path}/`);

/** Area of an address; unknown addresses belong to „Zuhause“. */
export function areaOf(pathname) {
  const path = slash(pathname);
  const all = areas();
  const own = all.find((a) => a.pages.some((p) => p.href === path));
  if (own) return own;
  return (path.startsWith('/settings/') && all.find((a) => a.id === 'technik')) || all[0];
}

/** Page of an address (or null). */
export function pageOf(pathname) {
  const path = slash(pathname);
  return [...pages, ...roomPages(), ...pluginPages(), settings, setupPage].find((p) => p.href === path) ?? null;
}

/** Label of a page in the current language (room tabs carry their own name) */
export const pageLabel = (p, kind = 'label') => (p.raw ? p.label : t(p[kind] ?? p.label));
