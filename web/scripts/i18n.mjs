// Translation check: every t('…') text in src/ needs an entry in src/lib/i18n/en.js.
//   npm run i18n            → lists missing and unused entries, exit code 1 if any are missing
//   npm run i18n -- --keys  → prints all texts (one JSON string per line)
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '../src');
const files = [];
(function walk(dir) {
  for (const f of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, f.name);
    if (f.isDirectory()) {
      if (f.name !== 'plugins') walk(p);
    } else if (/\.(svelte|js)$/.test(f.name) && !p.includes(`${path.sep}i18n${path.sep}`)) files.push(p);
  }
})(root);

// t('…'), t("…") and tKey('…'): the first argument as written in the code
const CALL = /\b(?:t|tKey)\(\s*('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")/g;
const keys = new Map();
for (const f of files) {
  const src = fs.readFileSync(f, 'utf8');
  for (const m of src.matchAll(CALL)) {
    const lit = m[1];
    // eslint-disable-next-line no-eval
    const key = lit[0] === '"' ? JSON.parse(lit) : JSON.parse('"' + lit.slice(1, -1).replace(/\\'/g, "'").replace(/"/g, '\\"') + '"');
    if (!keys.has(key)) keys.set(key, path.relative(root, f));
  }
}

if (process.argv.includes('--keys')) {
  for (const [k, f] of keys) console.log(JSON.stringify(k), '//', f);
  process.exit(0);
}

const { default: en } = await import(path.join(root, 'lib/i18n/en.js'));
const missing = [...keys].filter(([k]) => !(k in en));
const unused = Object.keys(en).filter((k) => !keys.has(k) && !k.startsWith('@'));
for (const [k, f] of missing) console.log(`missing  ${JSON.stringify(k)}  (${f})`);
if (process.argv.includes('--unused')) for (const k of unused) console.log(`unused   ${JSON.stringify(k)}`);
// t() used without importing it: the page would crash at run time ("t is not a function")
const USES = /(^|[^.\w$])t\(\s*['"`]/m;
const IMPORTS = /import\s*\{[^}]*\bt\b[^}]*\}\s*from|(?:const|let|function)\s+t\b/;
const unimported = files.filter((f) => {
  const src = fs.readFileSync(f, 'utf8');
  return USES.test(src) && !IMPORTS.test(src);
});
for (const f of unimported) console.log(`no import  t() in ${path.relative(root, f)}`);
console.log(`${keys.size} texts, ${missing.length} missing, ${unused.length} unused`);
process.exit(missing.length || unimported.length ? 1 : 0);
