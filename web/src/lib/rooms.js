// Rooms come from the configuration (rooms: in dashboard.yaml or Settings → Setup → Rooms).
// Rooms with the same `group` share one tab in the area Rooms, all others get their own.
import { conf } from '$lib/config.svelte.js';
import { ICONS, iconPath } from '$lib/iconNames.js';

const slug = (s) =>
  s
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '') || 'group';

/** Rooms with their icon as path */
export const rooms = () => conf.rooms.map((r) => ({ ...r, path: iconPath(r.icon, ICONS.home) }));

export const roomLights = (room) => (room.lights ?? []).map((l) => l.entity);

/** Tabs of the area Rooms: { id, name, path, rooms } */
export function roomTabs() {
  const tabs = [];
  for (const r of rooms()) {
    if (!r.group) {
      tabs.push({ id: r.id, name: r.name, path: r.path, rooms: [r] });
      continue;
    }
    const id = `g-${slug(r.group)}`;
    const tab = tabs.find((t) => t.id === id);
    if (tab) tab.rooms.push(r);
    else tabs.push({ id, name: r.group, path: r.path, rooms: [r] });
  }
  return tabs;
}

/** Address of a room: its tab, for shared tabs with a jump to the room */
export function roomHref(id) {
  const tabs = roomTabs();
  const tab = tabs.find((t) => t.rooms.some((r) => r.id === id)) ?? tabs[0];
  if (!tab) return '/rooms/';
  return tab.rooms.length > 1 ? `/rooms/${tab.id}/#${id}` : `/rooms/${tab.id}/`;
}
