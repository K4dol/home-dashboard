<script>
  import { t } from '$lib/i18n.svelte.js';
  // Verlauf der verschickten Meldungen eines Tages – auch die, die gerade niemand abonniert hat.
  // Oben die Zeitleiste, darunter die Liste; Farbe = Bereich der Seite, die die Meldung öffnet.
  import { getNotifyHistory, Unauthorized } from '$lib/api.js';
  import { fmtClock } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { notifyArea, notifyIcon, onArea } from '$lib/notify.js';
  import { session } from '$lib/session.svelte.js';
  import Icon from './Icon.svelte';
  import NotifyTimeline from './NotifyTimeline.svelte';

  const dayFmt = new Intl.DateTimeFormat('de-AT', { weekday: 'long', day: 'numeric', month: 'long' });

  const iso = (d) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const shift = (day, n) => {
    const [y, m, d] = day.split('-').map(Number);
    return iso(new Date(y, m - 1, d + n));
  };
  const today = () => iso(new Date());

  let day = $state(today());
  let entries = $state([]);
  let loaded = $state(false);
  let busy = $state(false);
  let error = $state('');
  let kind = $state('');
  let picked = $state(null);
  let seq = 0;

  async function load() {
    const mine = ++seq;
    busy = true;
    error = '';
    try {
      const r = await getNotifyHistory(day);
      if (mine !== seq) return;
      entries = r.map((e, n) => ({ ...e, id: `${e.ts}-${n}`, area: notifyArea(e.url) }));
    } catch (e) {
      if (mine !== seq) return;
      if (e instanceof Unauthorized) session.user = null;
      error = e.message;
      entries = [];
    }
    busy = false;
    loaded = true;
  }

  $effect(() => {
    void day;
    picked = null;
    load();
  });

  function go(next) {
    // Leeres Datumsfeld (gelöscht) oder Zukunft: beim heutigen Tag bleiben
    day = !next || next > today() ? today() : next;
  }

  // Arten, die an diesem Tag vorkommen, für die Auswahl; die gewählte bleibt auch ohne Treffer
  const kinds = $derived.by(() => {
    const map = new Map(entries.map((e) => [e.kind, cleanTitle(e)]));
    if (kind && !map.has(kind)) map.set(kind, kind);
    return [...map].sort((a, b) => a[1].localeCompare(b[1], 'de-AT'));
  });
  const shown = $derived(kind ? entries.filter((e) => e.kind === kind) : entries);

  function label(d) {
    if (d === today()) return t('Heute');
    if (d === shift(today(), -1)) return t('Gestern');
    return dayFmt.format(new Date(`${d}T12:00:00`));
  }

  // „Alarm 327“ → Auswahl „Alarm“
  const cleanTitle = (e) => (e.title ?? e.kind).replace(/\s+\d+$/, '');

  // Die Uhrzeit hängt schon am Text der Meldung; hier steht sie rechts
  const body = (e) => (e.body ?? '').replace(/ · \d\d:\d\d Uhr$/, '');

  function reach(e) {
    if (!e.devices) return t('an kein Gerät');
    if (e.sent === e.devices) return e.devices === 1 ? t('an 1 Gerät') : t('an {devices} Geräte', { devices: e.devices });
    return t('an {sent} von {devices} Geräten', { sent: e.sent, devices: e.devices });
  }

  function pick(id) {
    picked = id;
    document.getElementById(`meldung-${id}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
</script>

<div class="nav">
  <button class="icon" onclick={() => go(shift(day, -1))} aria-label={t('Vortag')}><Icon path={i.mdiChevronLeft} /></button>
  <input type="date" value={day} max={today()} onchange={(e) => go(e.currentTarget.value)} aria-label={t('Tag')} />
  <button class="icon" onclick={() => go(shift(day, 1))} disabled={day >= today()} aria-label={t('Folgetag')}><Icon path={i.mdiChevronRight} /></button>
  {#if day !== today()}<button onclick={() => go(today())}>{t('Heute')}</button>{/if}
</div>

<div class="bar">
  <span class="when">{label(day)}{#if loaded && !error} · {shown.length === 1 ? t('1 Meldung') : t('{length} Meldungen', { length: shown.length })}{/if}</span>
  <select bind:value={kind} aria-label={t('Meldungsart')}>
    <option value="">{t('Alle Arten')}</option>
    {#each kinds as [k, title] (k)}
      <option value={k}>{title}</option>
    {/each}
  </select>
  <button class="icon" onclick={load} disabled={busy} aria-label={t('Neu laden')}><Icon path={i.mdiRefresh} /></button>
</div>

{#if error}
  <p class="problem" role="alert">{error}</p>
{:else if !loaded}
  <p class="empty">{t('Lade Verlauf …')}</p>
{:else if !shown.length}
  <p class="empty">{kind ? t('Keine Meldung dieser Art an diesem Tag.') : t('An diesem Tag gab es keine Meldungen.')}</p>
{:else}
  <NotifyTimeline items={shown} {day} onpick={pick} />
{/if}

<div class="list" aria-busy={busy}>
  {#each shown as e (e.id)}
    <div class="ctl" class:picked={picked === e.id} id="meldung-{e.id}">
      <span class="ico" style:--tone-bg="var(--{e.area.id})" style:--tone={onArea(e.area.id)} title={e.area.label}>
        <Icon path={notifyIcon(e.kind, e.icon)} />
      </span>
      <div>
        <div class="name">{e.title}</div>
        <div class="sub">
          {#if body(e)}{body(e)} · {/if}{reach(e)}
        </div>
      </div>
      <time class="num" datetime={e.time}>{fmtClock(e.time)}</time>
    </div>
  {/each}
</div>

<style>
  .nav, .bar { display: flex; gap: 0.5rem; align-items: center; }
  .nav { margin-bottom: 0.5rem; }
  .nav input { flex: 1; min-width: 0; }
  .bar { flex-wrap: wrap; margin-bottom: 0.4rem; }
  .when { flex: 1 1 10rem; font-weight: 650; font-stretch: 94%; }
  .bar select { flex: 0 1 12rem; min-width: 0; }
  .icon { display: inline-grid; place-items: center; padding-inline: 0.6rem; }
  .icon :global(svg) { width: 1.15rem; height: 1.15rem; }
  .list[aria-busy='true'] { opacity: 0.6; }
  time { color: var(--muted); font-size: 0.85rem; align-self: start; padding-top: 0.15rem; }
  .sub { overflow-wrap: anywhere; }
  .ctl { scroll-margin-block: 5rem; transition: background-color 0.3s; }
  .picked { background: var(--sunk); box-shadow: -0.5rem 0 0 var(--sunk), 0.5rem 0 0 var(--sunk); }
</style>
