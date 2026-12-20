// Hell oder dunkel: folgt dem System, bis jemand es von Hand umstellt. Die Wahl liegt nur in
// diesem Browser (localStorage); ohne Speicher gilt einfach das System.
const KEY = 'zuhause-theme';
const media = typeof matchMedia === 'function' ? matchMedia('(prefers-color-scheme: dark)') : null;

function stored() {
  try {
    const v = localStorage.getItem(KEY);
    return v === 'light' || v === 'dark' ? v : null;
  } catch {
    return null;
  }
}

export const theme = $state({ choice: stored(), dark: false });

function apply() {
  theme.dark = theme.choice ? theme.choice === 'dark' : !!media?.matches;
  const root = document.documentElement;
  if (theme.choice) root.dataset.theme = theme.choice;
  else delete root.dataset.theme;
  paintStatusBar();
}

/** Statusleiste (Android, installierte App) in der Farbe des aktiven Bereichs. */
export function paintStatusBar() {
  const meta = document.querySelector('meta[name="theme-color"]');
  if (!meta) return;
  const color = getComputedStyle(document.documentElement).getPropertyValue('--chapter').trim();
  if (color) meta.setAttribute('content', color);
}

/** Wählt hell, dunkel oder (null) wieder das System. */
export function setTheme(choice) {
  theme.choice = choice;
  try {
    if (choice) localStorage.setItem(KEY, choice);
    else localStorage.removeItem(KEY);
  } catch {
    // ohne Speicher gilt die Wahl nur bis zum Neuladen
  }
  apply();
}

export function toggleTheme() {
  setTheme(theme.dark ? 'light' : 'dark');
}

export function initTheme() {
  apply();
  media?.addEventListener('change', apply);
  return () => media?.removeEventListener('change', apply);
}
