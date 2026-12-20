<script>
  // Setup (administrators): switch modules on and off, assign entities to their roles, set
  // options and rooms. Saves config/dashboard.yaml through the backend, which checks
  // everything first. Notifications, vacuums, live streams … stay in the file.
  import { api, Unauthorized } from '$lib/api.js';
  import { conf, loadConfig } from '$lib/config.svelte.js';
  import { lang, t, tr } from '$lib/i18n.svelte.js';
  import { ICONS, iconPath } from '$lib/iconNames.js';
  import * as i from '$lib/icons.js';
  import { session } from '$lib/session.svelte.js';
  import Icon from '$lib/ui/Icon.svelte';
  import Section from '$lib/ui/Section.svelte';

  let schema = $state(null);
  let cfg = $state(null);
  let file = $state('');
  let canRestart = $state(false);
  let entities = $state([]);
  let error = $state('');
  let entityError = $state('');
  let saving = $state(false);
  let saved = $state(false);
  let restarting = $state(false);
  let open = $state(null);
  let dirty = $state(false);

  async function load() {
    try {
      const [s, c] = await Promise.all([api('/setup/schema'), api('/setup')]);
      schema = s;
      cfg = { general: {}, modules: {}, rooms: [], ...c.config };
      cfg.general ??= {};
      cfg.modules ??= {};
      cfg.rooms ??= [];
      file = c.file;
      canRestart = c.restart;
    } catch (e) {
      if (e instanceof Unauthorized) session.user = null;
      error = e.message;
      return;
    }
    try {
      entities = await api('/setup/entities');
    } catch (e) {
      entityError = t('Entitäten aus Home Assistant nicht geladen: {error}', { error: e.message });
    }
  }
  $effect(() => {
    if (session.perms.admin) load();
  });

  // ---- entity lists for the pickers (one <datalist> per set of domains) --------------------

  const listId = (domains) => `ents-${(domains.length ? domains : ['all']).join('-')}`;
  const datalists = $derived.by(() => {
    if (!schema) return [];
    const sets = new Map([['', []]]);
    const add = (r) => {
      sets.set(r.domains.join(' '), r.domains);
      for (const f of r.fields ?? []) add(f);
    };
    for (const m of schema.modules) for (const r of m.roles) add(r);
    for (const k of Object.values(ROOM_KINDS)) sets.set(k.domains.join(' '), k.domains);
    return [...sets.values()].map((domains) => ({
      id: listId(domains),
      items: entities.filter((e) => !domains.length || domains.includes(e.id.split('.')[0]))
    }));
  });
  const known = $derived(new Map(entities.map((e) => [e.id, e])));
  const unknownId = (id) => entities.length > 0 && !!id && !id.includes('*') && !known.has(id);

  // ---- modules ------------------------------------------------------------------------------

  const isOn = (key) => (cfg.modules[key] ? cfg.modules[key].enabled !== false : !!conf.modules[key]);
  function setOn(key, value) {
    cfg.modules[key] ??= { entities: {}, options: {} };
    cfg.modules[key].enabled = value;
    dirty = true;
  }
  const mod = (key) => {
    cfg.modules[key] ??= { enabled: isOn(key), entities: {}, options: {} };
    cfg.modules[key].entities ??= {};
    cfg.modules[key].options ??= {};
    return cfg.modules[key];
  };
  const filled = (m) => Object.values(cfg.modules[m.key]?.entities ?? {}).filter((v) => (Array.isArray(v) ? v.length : v)).length;

  const asList = (v) => (Array.isArray(v) ? v : v ? [v] : []);
  function setMany(target, key, list) {
    target[key] = list;
    dirty = true;
  }
  function setOne(target, key, value) {
    const v = value.trim();
    if (v) target[key] = v;
    else delete target[key];
    dirty = true;
  }
  function optionValue(m, o) {
    const v = cfg.modules[m.key]?.options?.[o.key];
    if (v === undefined) return o.type === 'list' ? (o.default ?? []).join(', ') : (o.default ?? '');
    return o.type === 'list' ? asList(v).join(', ') : v;
  }
  function setOption(m, o, raw) {
    const opts = mod(m.key).options;
    let v = raw;
    if (o.type === 'list') v = String(raw).split(',').map((s) => s.trim()).filter(Boolean);
    else if (o.type === 'int') v = raw === '' ? undefined : parseInt(raw, 10);
    else if (o.type === 'float') v = raw === '' ? undefined : parseFloat(raw);
    if (v === undefined || (typeof v === 'number' && !Number.isFinite(v))) delete opts[o.key];
    else opts[o.key] = v;
    dirty = true;
  }
  function addItem(m, r) {
    const list = asList(mod(m.key).entities[r.key]);
    mod(m.key).entities[r.key] = [...list, { name: '' }];
    dirty = true;
  }
  function removeItem(m, r, k) {
    mod(m.key).entities[r.key] = asList(mod(m.key).entities[r.key]).filter((_, n) => n !== k);
    dirty = true;
  }

  // ---- rooms --------------------------------------------------------------------------------

  const ROOM_KINDS = {
    lights: { label: t('Lichter'), domains: ['light', 'switch'] },
    covers: { label: t('Rollos'), domains: ['cover'] },
    scenes: { label: t('Szenen'), domains: ['scene', 'script'] },
    climates: { label: t('Klima'), domains: ['climate'] },
    switches: { label: t('Schalter'), domains: ['switch', 'input_boolean', 'fan', 'automation'] },
    selects: { label: t('Auswahl'), domains: ['select', 'input_select'] },
    sirens: { label: t('Mit Bestätigung (Sirene, Schloss)'), domains: ['siren', 'lock'] },
    sensors: { label: t('Messwerte'), domains: ['sensor', 'binary_sensor'] }
  };
  const slug = (s) => (s ?? '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 32);
  let openRoom = $state(null);
  function addRoom() {
    cfg.rooms = [...cfg.rooms, { id: '', name: '', icon: 'sofa', lights: [] }];
    openRoom = cfg.rooms.length - 1;
    dirty = true;
  }
  function removeRoom(k) {
    cfg.rooms = cfg.rooms.filter((_, n) => n !== k);
    openRoom = null;
    dirty = true;
  }
  function moveRoom(k, d) {
    const r = [...cfg.rooms];
    const [x] = r.splice(k, 1);
    r.splice(k + d, 0, x);
    cfg.rooms = r;
    openRoom = k + d;
    dirty = true;
  }
  function roomName(room, value) {
    const auto = !room.id || room.id === slug(room.name);
    room.name = value;
    if (auto) room.id = slug(value);
    dirty = true;
  }

  // ---- save ---------------------------------------------------------------------------------

  /** Leave out empty values, so the file stays short */
  function clean(c) {
    const out = structuredClone($state.snapshot(c));
    for (const [k, m] of Object.entries(out.modules ?? {})) {
      for (const [r, v] of Object.entries(m.entities ?? {})) {
        if (Array.isArray(v)) {
          const list = v
            .map((x) => (typeof x === 'object' && x ? Object.fromEntries(Object.entries(x).filter(([, y]) => (Array.isArray(y) ? y.length : y !== '' && y != null))) : x))
            .filter((x) => (typeof x === 'object' ? Object.keys(x).length : x));
          if (list.length) m.entities[r] = list;
          else delete m.entities[r];
        } else if (!v) delete m.entities[r];
      }
      if (!Object.keys(m.entities ?? {}).length) delete m.entities;
      if (!Object.keys(m.options ?? {}).length) delete m.options;
      if (m.enabled !== false) delete m.enabled;
      out.modules[k] = m;
    }
    out.rooms = (out.rooms ?? []).map((r) => {
      for (const kind of Object.keys(ROOM_KINDS)) {
        r[kind] = (r[kind] ?? []).filter((e) => e.entity);
        for (const e of r[kind]) for (const f of ['name', 'icon', 'tone']) if (!e[f]) delete e[f];
        if (!r[kind].length) delete r[kind];
      }
      if (!r.group) delete r.group;
      if (!r.wake) delete r.wake;
      return r;
    });
    for (const f of ['title', 'locale']) if (!out.general[f]) delete out.general[f];
    return out;
  }

  async function save() {
    saving = true;
    error = '';
    saved = false;
    try {
      const r = await api('/setup', { method: 'PUT', body: JSON.stringify(clean(cfg)) });
      canRestart = r.restart;
      saved = true;
      dirty = false;
      await loadConfig();
    } catch (e) {
      if (e instanceof Unauthorized) session.user = null;
      error = e.message;
    }
    saving = false;
  }

  async function restart() {
    restarting = true;
    try {
      await api('/setup/restart', { method: 'POST' });
    } catch (e) {
      error = e.message;
      restarting = false;
      return;
    }
    // Wait until the service answers again, then load fresh
    const until = Date.now() + 60000;
    await new Promise((r) => setTimeout(r, 2500));
    while (Date.now() < until) {
      try {
        const res = await fetch('/api/health');
        if (res.ok) return location.reload();
      } catch {
        // still starting
      }
      await new Promise((r) => setTimeout(r, 1500));
    }
    restarting = false;
    error = t('Das Dashboard antwortet nach dem Neustart nicht. Bitte das Protokoll ansehen.');
  }

  const pageName = { overview: 'Übersicht', rooms: 'Räume', energy: 'Energie', camera: 'Kamera', babycam: 'Babyphone', heating: 'Heizung', car: 'Auto', devices: 'Geräte', weather: 'Wetter', pets: 'Tiere', plants: 'Pflanzen', server: 'Server', network: 'Netzwerk', mesh: 'Mesh' };
  // Modules with their own section in the file (no entity roles here)
  const FILE_ONLY = ['vacuum', 'plants', 'mesh'];
</script>

{#each datalists as d (d.id)}
  <datalist id={d.id}>
    {#each d.items as e (e.id)}<option value={e.id}>{e.name}</option>{/each}
  </datalist>
{/each}
<datalist id="icon-names">
  {#each Object.keys(ICONS) as name (name)}<option value={name}></option>{/each}
</datalist>

{#snippet picker(target, key, domains, label)}
  {@const v = target[key] ?? ''}
  <label class="pick">
    <span class="small muted">{label}</span>
    <input list={listId(domains)} value={v} placeholder={domains.length ? `${domains.join(', ')} …` : 'domain.entity'}
      class:bad={unknownId(v)} autocomplete="off" spellcheck="false" autocapitalize="none"
      onchange={(e) => setOne(target, key, e.currentTarget.value)} />
    {#if unknownId(v)}<span class="small warn">{t('Gibt es in Home Assistant nicht.')}</span>
    {:else if known.get(v)}<span class="small muted">{known.get(v).name} · {known.get(v).state} {known.get(v).unit}</span>{/if}
  </label>
{/snippet}

{#snippet many(target, key, domains, label)}
  {@const list = asList(target[key])}
  <div class="pick">
    <span class="small muted">{label}</span>
    {#each list as id, k (k)}
      <div class="row">
        <input list={listId(domains)} value={id} class:bad={unknownId(id)} autocomplete="off" spellcheck="false" autocapitalize="none"
          aria-label="{label} {k + 1}"
          onchange={(e) => setMany(target, key, list.map((x, n) => (n === k ? e.currentTarget.value.trim() : x)).filter(Boolean))} />
        <button type="button" class="icon-btn" aria-label={t('Entfernen')} onclick={() => setMany(target, key, list.filter((_, n) => n !== k))}>
          <Icon path={i.mdiClose} />
        </button>
      </div>
    {/each}
    <input list={listId(domains)} value="" placeholder={t('+ hinzufügen')} autocomplete="off" spellcheck="false" autocapitalize="none"
      aria-label={t('{label} hinzufügen', { label })}
      onchange={(e) => {
        const v = e.currentTarget.value.trim();
        if (v) setMany(target, key, [...list, v]);
        e.currentTarget.value = '';
      }} />
  </div>
{/snippet}

{#snippet role(target, r)}
  {#if r.kind === 'one'}
    {@render picker(target, r.key, r.domains, tr(r.label))}
  {:else if r.kind === 'many'}
    {@render many(target, r.key, r.domains, tr(r.label))}
  {/if}
  {#if r.help}<p class="small muted help">{tr(r.help)}</p>{/if}
{/snippet}

{#if !session.perms.admin}
  <p class="problem">{t('Nur für Administratoren.')}</p>
{:else if !schema || !cfg}
  {#if error}<p class="problem" role="alert">{error}</p>{:else}<p class="muted">{t('Lade Einrichtung …')}</p>{/if}
{:else}
  <div class="setup-top">
    <a href="/settings/" class="back"><Icon path={i.mdiChevronLeft} /> {t('Einstellungen')}</a>
    <span class="small muted file" title={file}>{file}</span>
  </div>

  {#if entityError}<p class="problem small">{entityError}</p>{/if}

  <div class="stack">
    <Section icon={i.mdiHomeOutline} title={t('Allgemein')}>
      <div class="grid">
        <label class="pick">
          <span class="small muted">{t('Name des Dashboards')}</span>
          <input value={cfg.general.title ?? ''} maxlength="40" placeholder="Home" oninput={(e) => ((cfg.general.title = e.currentTarget.value), (dirty = true))} />
        </label>
        <label class="pick">
          <span class="small muted">{t('Sprache (Vorgabe)')}</span>
          <select value={cfg.general.language ?? 'en'} onchange={(e) => ((cfg.general.language = e.currentTarget.value), (dirty = true))}>
            <option value="en">English</option>
            <option value="de">Deutsch</option>
          </select>
        </label>
        <label class="pick">
          <span class="small muted">{t('Zahlenformat (z. B. de-AT, en-US; leer = nach Sprache)')}</span>
          <input value={cfg.general.locale ?? ''} maxlength="20" placeholder={lang.code === 'de' ? 'de-AT' : 'en-GB'}
            oninput={(e) => ((cfg.general.locale = e.currentTarget.value.trim()), (dirty = true))} />
        </label>
      </div>
    </Section>

    <Section icon={i.mdiPuzzleOutline} title={t('Module')}>
      <p class="small muted">{t('Jedes Modul bringt Karten und Seiten mit. Ausgeschaltete Module verschwinden samt Seiten; ihre Zuordnungen bleiben erhalten. Leere Rollen blenden nur ihren Teil aus.')}</p>
      <ul class="mods">
        {#each schema.modules as m (m.key)}
          {@const on = isOn(m.key)}
          <li class:on>
            <div class="mhead">
              <span class="ico tone-{on ? 'accent' : 'off'}"><Icon path={iconPath(m.icon, i.mdiPuzzleOutline)} /></span>
              <button type="button" class="link mname" aria-expanded={open === m.key} onclick={() => (open = open === m.key ? null : m.key)}>
                <b>{tr(m.label)}</b>
                <span class="small muted">
                  {m.pages.map((p) => t(pageName[p] ?? p)).join(' · ')}{#if m.roles.length} · {t('{n} von {total} Rollen belegt', { n: filled(m), total: m.roles.length })}{/if}
                </span>
              </button>
              <button type="button" class="switch" role="switch" aria-checked={on} aria-label={tr(m.label)} onclick={() => setOn(m.key, !on)}></button>
            </div>
            {#if open === m.key}
              <div class="mbody">
                {#if m.help}<p class="small muted">{tr(m.help)}</p>{/if}
                {#if m.env_only}
                  <p class="small muted">{t('Wird über die .env des Servers eingerichtet (siehe README).')}</p>
                {/if}
                {#if FILE_ONLY.includes(m.key)}
                  <p class="small muted">{t('Die Einträge stehen in der Datei unter „{section}“ (siehe docs/configuration.md).', { section: m.key })}</p>
                {/if}
                {#each m.roles as r (r.key)}
                  {#if r.kind === 'items'}
                    {@const list = asList(mod(m.key).entities[r.key])}
                    <div class="items">
                      <div class="label">{tr(r.label)}</div>
                      {#if r.help}<p class="small muted help">{tr(r.help)}</p>{/if}
                      {#each list as item, k (k)}
                        <fieldset class="item">
                          <legend class="row">
                            <input class="iname" value={item.name ?? ''} placeholder={t('Name')} aria-label={t('Name')}
                              oninput={(e) => ((item.name = e.currentTarget.value), (dirty = true))} />
                            <input class="iicon" list="icon-names" value={item.icon ?? ''} placeholder={t('Symbol')} aria-label={t('Symbol')}
                              oninput={(e) => ((item.icon = e.currentTarget.value.trim()), (dirty = true))} />
                            {#if item.icon}<Icon path={iconPath(item.icon, i.mdiHelpCircleOutline)} />{/if}
                            <button type="button" class="icon-btn" aria-label={t('Eintrag entfernen')} onclick={() => removeItem(m, r, k)}>
                              <Icon path={i.mdiTrashCan} />
                            </button>
                          </legend>
                          {#each r.fields ?? [] as f (f.key)}
                            {@render role(item, f)}
                          {/each}
                          {#each r.texts ?? [] as tx (tx.key)}
                            <label class="pick">
                              <span class="small muted">{tr(tx.label)}</span>
                              <input value={item[tx.key] ?? ''} oninput={(e) => ((item[tx.key] = e.currentTarget.value), (dirty = true))} />
                            </label>
                          {/each}
                        </fieldset>
                      {/each}
                      <button type="button" class="add" onclick={() => addItem(m, r)}><Icon path={i.mdiPlus} /> {t('Eintrag hinzufügen')}</button>
                    </div>
                  {:else}
                    {@render role(mod(m.key).entities, r)}
                  {/if}
                {/each}
                {#if m.options.length}
                  <div class="label opts">{t('Einstellungen')}</div>
                  {#each m.options as o (o.key)}
                    {#if o.type === 'bool'}
                      <label class="check">
                        <input type="checkbox" checked={optionValue(m, o) === true} onchange={(e) => setOption(m, o, e.currentTarget.checked)} />
                        {tr(o.label)}
                      </label>
                    {:else}
                      <label class="pick">
                        <span class="small muted">{tr(o.label)}</span>
                        <input value={optionValue(m, o)} inputmode={o.type === 'int' || o.type === 'float' ? 'decimal' : undefined}
                          onchange={(e) => setOption(m, o, e.currentTarget.value)} />
                      </label>
                    {/if}
                    {#if o.help}<p class="small muted help">{tr(o.help)}</p>{/if}
                  {/each}
                {/if}
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    </Section>

    <Section icon={i.mdiFloorPlan} title={t('Räume')}>
      {#snippet actions()}
        <button class="add" onclick={addRoom}><Icon path={i.mdiPlus} /> {t('Raum')}</button>
      {/snippet}
      <p class="small muted">{t('Räume mit derselben Gruppe teilen sich einen Reiter. Jeder Raum zeigt nur, was ihm zugeordnet ist.')}</p>
      {#if !cfg.rooms.length}<p class="empty">{t('Noch keine Räume.')}</p>{/if}
      <ul class="mods">
        {#each cfg.rooms as room, k (k)}
          <li class="on">
            <div class="mhead">
              <span class="ico tone-accent"><Icon path={iconPath(room.icon, i.mdiHomeOutline)} /></span>
              <button type="button" class="link mname" aria-expanded={openRoom === k} onclick={() => (openRoom = openRoom === k ? null : k)}>
                <b>{room.name || t('Neuer Raum')}</b>
                <span class="small muted">{room.group ?? ''}{room.group ? ' · ' : ''}{t('{n} Einträge', { n: Object.keys(ROOM_KINDS).reduce((s, x) => s + (room[x]?.length ?? 0), 0) })}</span>
              </button>
              <button type="button" class="icon-btn" disabled={k === 0} aria-label={t('Nach oben')} onclick={() => moveRoom(k, -1)}><Icon path={i.mdiChevronUp} /></button>
              <button type="button" class="icon-btn" disabled={k === cfg.rooms.length - 1} aria-label={t('Nach unten')} onclick={() => moveRoom(k, 1)}><Icon path={i.mdiChevronDown} /></button>
            </div>
            {#if openRoom === k}
              <div class="mbody">
                <div class="grid">
                  <label class="pick">
                    <span class="small muted">{t('Name')}</span>
                    <input value={room.name} maxlength="60" oninput={(e) => roomName(room, e.currentTarget.value)} />
                  </label>
                  <label class="pick">
                    <span class="small muted">{t('Kennung (a–z, 0–9, _)')}</span>
                    <input value={room.id} maxlength="32" pattern="[a-z0-9_\-]+" oninput={(e) => ((room.id = e.currentTarget.value), (dirty = true))} />
                  </label>
                  <label class="pick">
                    <span class="small muted">{t('Symbol')}</span>
                    <input list="icon-names" value={room.icon ?? ''} oninput={(e) => ((room.icon = e.currentTarget.value.trim()), (dirty = true))} />
                  </label>
                  <label class="pick">
                    <span class="small muted">{t('Gruppe (Reiter)')}</span>
                    <input value={room.group ?? ''} maxlength="60" oninput={(e) => ((room.group = e.currentTarget.value), (dirty = true))} />
                  </label>
                </div>
                <label class="check">
                  <input type="checkbox" checked={!!room.wake} onchange={(e) => ((room.wake = e.currentTarget.checked), (dirty = true))} />
                  {t('Wecklicht-Einstellungen zeigen (Modul Automatik)')}
                </label>
                {#each Object.entries(ROOM_KINDS) as [kind, spec] (kind)}
                  {@const list = room[kind] ?? []}
                  <div class="pick">
                    <span class="small muted">{spec.label}</span>
                    {#each list as entry, n (n)}
                      <div class="row">
                        <input list={listId(spec.domains)} value={entry.entity} class:bad={unknownId(entry.entity)} autocomplete="off" spellcheck="false" autocapitalize="none"
                          aria-label={t('Entität')} onchange={(e) => ((entry.entity = e.currentTarget.value.trim()), (dirty = true))} />
                        <input class="iname" value={entry.name ?? ''} placeholder={known.get(entry.entity)?.name || t('Name')} aria-label={t('Name')}
                          oninput={(e) => ((entry.name = e.currentTarget.value), (dirty = true))} />
                        <button type="button" class="icon-btn" aria-label={t('Entfernen')} onclick={() => ((room[kind] = list.filter((_, x) => x !== n)), (dirty = true))}>
                          <Icon path={i.mdiClose} />
                        </button>
                      </div>
                    {/each}
                    <input list={listId(spec.domains)} value="" placeholder={t('+ hinzufügen')} autocomplete="off" spellcheck="false" autocapitalize="none"
                      aria-label={t('{label} hinzufügen', { label: spec.label })}
                      onchange={(e) => {
                        const v = e.currentTarget.value.trim();
                        if (v) room[kind] = [...list, { entity: v }];
                        e.currentTarget.value = '';
                        dirty = true;
                      }} />
                  </div>
                {/each}
                <div class="delete">
                  <button type="button" onclick={() => removeRoom(k)}><Icon path={i.mdiTrashCan} /> {t('Raum entfernen')}</button>
                </div>
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    </Section>

    <Section icon={i.mdiFileCogOutline} title={t('In der Datei')}>
      <p class="small muted">
        {t('Meldungen, Staubsauger, Live-Kamera, Pflanzen, Mesh, Shellys und Links stehen nur in der Datei. Beispiele: config/dashboard.example.yaml und docs/configuration.md.')}
      </p>
    </Section>
  </div>

  <div class="savebar" class:dirty>
    {#if error}<p class="problem" role="alert">{error}</p>{/if}
    {#if saved && !dirty}
      <p class="ok" role="status">
        {canRestart ? t('Gespeichert. Seiten und Rechte gelten sofort; Meldungen und Staubsauger nach einem Neustart.') : t('Gespeichert. Für Meldungen und Staubsauger das Dashboard neu starten.')}
      </p>
    {/if}
    <div class="buttons">
      {#if saved && canRestart}
        <button type="button" disabled={restarting} onclick={restart}><Icon path={i.mdiRestart} /> {restarting ? t('Startet neu …') : t('Neu starten')}</button>
      {/if}
      <button type="button" class="primary" disabled={saving || !dirty} onclick={save}>{saving ? t('Speichere …') : t('Speichern')}</button>
    </div>
  </div>
{/if}

<style>
  .setup-top { display: flex; align-items: center; justify-content: space-between; gap: 1rem; margin-bottom: 0.75rem; }
  .back { display: inline-flex; align-items: center; gap: 0.2rem; }
  .back :global(svg) { width: 1.2rem; height: 1.2rem; }
  .file { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr)); gap: 0.75rem; }
  .pick { display: grid; gap: 0.25rem; margin: 0.5rem 0; }
  .pick input, .pick select { width: 100%; min-width: 0; }
  .row { display: flex; gap: 0.4rem; align-items: center; }
  .row input { flex: 1; min-width: 0; }
  .row .iname { flex: 0.8; }
  .row .iicon { flex: 0.6; }
  .row :global(svg) { width: 1.2rem; height: 1.2rem; flex: none; }
  .bad { border-color: var(--red) !important; }
  .warn { color: var(--red); }
  .help { margin: -0.2rem 0 0.4rem; }
  .mods { list-style: none; margin: 0.5rem 0 0; padding: 0; }
  .mods > li { border-top: 1px solid var(--border); }
  .mhead { display: flex; align-items: center; gap: 0.6rem; padding: 0.55rem 0; }
  .mname { flex: 1; min-width: 0; display: grid; text-align: left; gap: 0.1rem; color: inherit; }
  .mname span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  li:not(.on) .mname b { color: var(--muted); }
  .mbody { padding: 0 0 0.9rem 2.6rem; }
  @media (max-width: 719px) { .mbody { padding-left: 0; } }
  .items { margin: 0.75rem 0; }
  .item { border: 1px solid var(--border); border-radius: var(--radius, 0.5rem); padding: 0.4rem 0.75rem 0.6rem; margin: 0.5rem 0; }
  .item legend { padding: 0 0.25rem; width: calc(100% - 0.5rem); }
  .add { display: inline-flex; align-items: center; gap: 0.35rem; }
  .add :global(svg), .delete :global(svg) { width: 1.1rem; height: 1.1rem; }
  .opts { margin-top: 0.9rem; }
  .check { display: flex; align-items: center; gap: 0.5rem; margin: 0.5rem 0; }
  .delete { display: flex; justify-content: flex-end; margin-top: 0.75rem; }
  .delete button { display: inline-flex; align-items: center; gap: 0.35rem; }
  /* above the tab bar on phones (layout: main has 5.25rem bottom padding for it) */
  .savebar { position: sticky; bottom: calc(4.75rem + env(safe-area-inset-bottom)); margin-top: 1rem; padding: 0.75rem; display: grid; gap: 0.5rem;
    background: var(--surface, var(--bg)); border: 1px solid var(--border); border-radius: var(--radius, 0.5rem); }
  @media (min-width: 1024px) { .savebar { bottom: 0.5rem; } }
  .buttons { display: flex; justify-content: flex-end; gap: 0.5rem; flex-wrap: wrap; }
  .buttons :global(svg) { width: 1.1rem; height: 1.1rem; vertical-align: -0.2em; }
  .ok { color: var(--green); margin: 0; }
  .problem { margin: 0; }
</style>
