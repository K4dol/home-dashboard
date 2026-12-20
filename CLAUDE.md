# Home Dashboard – notes for Claude Code

A dashboard in front of Home Assistant. Backend `src/homedash` (FastAPI, Python 3.12, uv),
frontend `web/` (SvelteKit 5 with runes, adapter-static). Setup: README.md, configuration:
docs/configuration.md, modules and roles: docs/modules.md (generated), plugins: docs/plugins.md.
Private notes for your own installation belong in `CLAUDE.local.md` (not in git).

# Architecture
- Features are modules in `src/homedash/modules.py`. Each module has roles (`one`, `many`,
  `items`) filled with entity ids in `dashboard.yaml`. The browser allowlist is derived from that
  (`setup.access`) – there is no second list. Pages ask for roles (`ent('energy', 'pv_power')`)
  and never name entity ids. A card whose roles are empty is hidden.
- New role or option: add it in `modules.py`, run `uv run python scripts/modules_doc.py`
  (a test checks docs/modules.md), and give the example config a placeholder if it helps.
- Private extensions: `plugins/*.py` (backend) and `web/src/plugins/*.svelte` (frontend), both
  gitignored. Nothing house-specific goes into this repository.
- `DEMO=true` runs on made-up values (`homedash.demo`) and ignores every service in `.env`.

# Rules
- The HA token stays in the backend: never send it to the browser, log it or commit it.
- The browser sees only configured entities and may only call the services allowed for their
  domain (`DOMAIN_SERVICES`), targets only by `entity_id`. Roles without `control` are display
  only.
- No action that changes Home Assistant's configuration (automations, restarts, integrations …).
- The API requires login; the login rate limit stays.
- Permissions (`homedash.auth`): admin, control and camera are checked in the backend through
  dependencies (`AdminUser`, `ControlUser`, `CameraUser`); pages only in the frontend. Roles:
  admin, user, guest (QR code, time-limited session without an account; never admin, no
  `AccountUser`). A new page goes into `PAGES` in `auth.py` and `web/src/lib/pages.js` (a test
  compares them) and into an area there.
- Shelly direct path (`shelly.py`): only on/off/toggle and only after `policy.check_call`.
- Risky switches (sirens, unlocking doors, cancelling a print) need a second tap.
- Never put real data into the repository: no IP addresses or host names of a real network, no
  names of people, no addresses or coordinates, no camera images. Use placeholders
  (`sensor.your_…`, `YOUR_HOST`) and documentation IP ranges (192.0.2.x, 198.51.100.x,
  203.0.113.x) in tests.

# Texts and design
- Two languages. Source strings are German and are the keys: `t('Text {x}', { x })`;
  English in `web/src/lib/i18n/en.js`. `npm run i18n` lists missing translations (must be 0).
  Backend error messages that reach the browser are translated with `tMsg` (same file).
- Numbers and dates through `$lib/format.js` (locale from the configuration).
- Font Archivo (variable, narrow digits), areas as flat chapter colours (`--zuhause` …
  `--technik` in `web/src/app.css`), hairlines instead of shadows, tab bar at the bottom on
  phones, light/dark via `data-theme`. Dark tokens exist twice (media query and
  `[data-theme='dark']`) and must stay identical.
- Charts: one y-axis, a legend from two series on, series colours `--s1…--s8` in fixed order.

# Before you finish
`uv run pytest`, `uv run ruff check src tests scripts`, `cd web && npx svelte-check`,
`npm run i18n` and `npm run build`.
