// Two languages: German is the source text in the code, English comes from i18n/en.js.
//   t('Alle Lichter aus')                 → „All lights off“ in English
//   t('{n} Lichter an', { n: 3 })         → „3 lights on“
// Missing translations show the German text (the check `npm run i18n` lists them).
// Messages from the backend are German sentences too; tMsg() translates them, also with
// variable parts (patterns in en.js with {…}).
import en from '$lib/i18n/en.js';

// Texts in tables are translated once when the code loads, so switching reloads the page.
// Order: chosen on this device → default of the dashboard (remembered from /api/brand) → browser.
const KEY = 'homedash-lang';
const DEFAULT_KEY = 'homedash-lang-default';
const store = typeof localStorage !== 'undefined' ? localStorage : null;
const stored = store?.getItem(KEY);
const remembered = store?.getItem(DEFAULT_KEY);

const browser = typeof navigator !== 'undefined' && navigator.language?.startsWith('de') ? 'de' : 'en';
export const lang = $state({ code: stored ?? remembered ?? browser, chosen: !!stored });
if (typeof document !== 'undefined') document.documentElement.lang = lang.code;

/** Language of the dashboard as configured, unless this browser chose one itself */
export function setDefaultLanguage(code) {
  if (code !== 'de' && code !== 'en') return;
  const before = store?.getItem(DEFAULT_KEY);
  store?.setItem(DEFAULT_KEY, code);
  if (!lang.chosen && code !== lang.code && before !== code) location.reload();
}

export function setLanguage(code) {
  if (code === lang.code && lang.chosen) return;
  store?.setItem(KEY, code);
  location.reload();
}

const fill = (s, vars) => (vars ? s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : s);

/** Translate a German source text. */
export function t(text, vars) {
  const s = lang.code === 'en' ? (en[text] ?? text) : text;
  return fill(s, vars);
}

/** Pick by language: tr({ de: 'Küche', en: 'Kitchen' }) – for labels from the backend */
export const tr = (o) => (o && typeof o === 'object' ? (o[lang.code] ?? o.en ?? o.de ?? '') : (o ?? ''));

// Patterns for backend messages with variable parts: "{x} ist nicht freigegeben." → regex
const patterns = Object.keys(en)
  .filter((k) => k.includes('{'))
  .map((k) => {
    const names = [];
    const re = k.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\\?\{(\w+)\\?\}/g, (_, n) => {
      names.push(n);
      return '(.+?)';
    });
    return { re: new RegExp(`^${re}$`), names, key: k };
  });

/** Translate a message that came from the server (German sentence). */
export function tMsg(text) {
  if (lang.code !== 'en' || typeof text !== 'string') return text;
  if (en[text]) return en[text];
  for (const p of patterns) {
    const m = text.match(p.re);
    if (m) return fill(en[p.key], Object.fromEntries(p.names.map((n, i) => [n, m[i + 1]])));
  }
  return text;
}
