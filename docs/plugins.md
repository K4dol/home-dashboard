# Private extensions (plugins)

Some things only make sense in your own home: a special heat pump alarm, a floor plan, a
watch app. Keep them out of this repository and load them as plugins. Both plugin folders are in
`.gitignore`, so `git pull` never touches them. `scripts/deploy.sh` copies them to the server
along with the rest.

> Plugins run with the full rights of the dashboard. Only install code you wrote or read.

## Backend: `plugins/<name>.py`

A plugin is a Python file with a `setup(ctx)` function, loaded once at start (folder:
`PLUGINS_DIR`, default `plugins/` in the project). Bigger plugins can be a folder with an
`__init__.py` (a package): its modules import each other relatively (`from . import helpers`).
Names starting with `_` are not loaded as plugins. A plugin that fails is logged and skipped.

```python
# plugins/hello.py
def setup(ctx):
    greeting = ctx.settings.get("greeting", "Hello")      # from dashboard.yaml → plugins: hello:

    @ctx.app.get("/api/x/hello")
    async def hello(user: ctx.auth.CurrentUser):           # login required
        return {"text": f"{greeting}, {user.name}"}
```

`ctx` gives you:

| Field | What it is |
|---|---|
| `app` | the FastAPI app – add routes under `/api/x/…` |
| `auth` | `homedash.auth`: dependencies `CurrentUser`, `ControlUser`, `AdminUser`, `CameraUser` |
| `ha` | the Home Assistant connection (`states`, `call_service`, `history` …). It applies the same allowlist as the browser |
| `cfg`, `env` | the configuration and the `.env` settings |
| `notifier` | web push (`await ctx.notifier.send(kind, {...})`) |
| `users` | the user store |
| `settings` | this plugin's section `plugins: <name>:` from `dashboard.yaml` |
| `services` | other parts of the dashboard (events, network, vacuum, policy …) |
| `tasks` | append coroutine functions here; they run with the app and stop with it |
| `visible`, `controls` | add entity ids or glob patterns the browser may see / switch |
| `add_page(key, default=True)` | a page that admins can grant like any other; `default=False` = new accounts don't get it |

For a route that needs your page's permission, use `ctx.auth.require_page("<key>", "<label>")` as
a dependency. When an account is deleted, the functions in `ctx.app.state.on_user_removed` are
called with the user name (to drop tokens your plugin keeps).

Rules that still apply in a plugin: keep the HA token in the backend, check permissions with the
`auth` dependencies, and never call services that change Home Assistant's configuration.

## Frontend: `web/src/plugins/<name>.svelte`

Svelte components in this folder are built into the app. A component says where it goes in
`<script module>`:

```svelte
<script module>
  import { mdiNoteText } from '@mdi/js';
  // either a place on an existing page …
  export const slot = 'heating';
  // … or a page of its own under /x/notes/ (register the key with ctx.add_page('notes'))
  // export const page = { key: 'notes', label: 'Notes', icon: mdiNoteText, area: 'raeume' };
</script>

<script>
  import { api } from '$lib/api.js';
  let text = $state('');
  $effect(() => { api('/x/hello').then((r) => (text = r.text)); });
</script>

<p>{text}</p>
```

Places (`slot`): `overview`, `energy`, `heating`, `heating-status`, `camera`, `settings`.
Areas for pages: `zuhause`, `raeume`, `energie`, `kamera`, `geraete` (default), `netzwerk`.

Rebuild the frontend after adding or changing a plugin (`npm run build`, or just
`scripts/deploy.sh`).

## Keeping your own setup in a private repository

A setup that works well:

```
my-home/                  # private git repository
├── dashboard.yaml        # your configuration
├── go2rtc.yaml           # your camera streams
├── plugins/              # backend plugins
└── web-plugins/          # frontend plugins
```

Before deploying, link or copy the folders into the dashboard checkout (`plugins/`,
`web/src/plugins/`, `deploy/go2rtc.yaml`). Put `dashboard.yaml` on the server into `DATA_DIR`,
or point `CONFIG_FILE` at it.
