// Private extensions of the frontend: Svelte files in web/src/plugins/ (not in the repository).
// A plugin file exports in <script module> what it is:
//   export const slot = 'heating';            → shown on the heating page (see <Slot name=…>)
//   export const page = { key: 'notes', label: 'Notes', icon: mdiNoteText, area: 'raeume' };
//                                             → own page under /x/notes/ (backend registers the key)
const files = import.meta.glob('/src/plugins/*.svelte', { eager: true });

export const plugins = Object.entries(files).map(([path, m]) => ({
  name: path.split('/').pop().replace('.svelte', ''),
  component: m.default,
  slot: m.slot ?? null,
  page: m.page ?? null
}));

/** Components for a place on a page */
export const forSlot = (name) => plugins.filter((p) => p.slot === name);
