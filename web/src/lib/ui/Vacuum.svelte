<script>
  import { t } from '$lib/i18n.svelte.js';
  // Staubsauger eines Geschosses: Zustand und Steuerung, Schnellstart mit vier Voreinstellungen
  // und Start für ausgewählte Räume (auf der Karte oder in der Liste). Die Einstellung jedes
  // Starts setzt das Backend (config/dashboard.yaml → vacuum.<key>).
  import { Unauthorized } from '$lib/api.js';
  import { fmt, fmtDateTime, label } from '$lib/format.js';
  import { attr, call, entity, num, st, toast } from '$lib/ha.svelte.js';
  import * as i from '$lib/icons.js';
  import { session } from '$lib/session.svelte.js';
  import { ACTIVITY, activity, presetRooms, roomName, rooms as mapRooms, startClean } from '$lib/vacuum.js';
  import Icon from './Icon.svelte';
  import VacuumMap from './VacuumMap.svelte';
  import Values from './Values.svelte';

  let { robot } = $props();

  const VAC = $derived(robot.vac);
  const v = (s) => robot.prefix + s;
  const rooms = $derived(mapRooms(robot));
  const status = $derived(st(VAC));
  const doing = $derived(activity(robot));
  const running = $derived(doing === 'cleaning' || doing === 'returning');
  const reachable = $derived(!!status && status !== 'unavailable');
  const control = $derived(!!session.perms?.control);
  const current = $derived(status === 'cleaning' ? attr(VAC, 'current_segment') : null);
  const nameOf = (id) => rooms.find((r) => r.id === id)?.name;

  let selected = $state([]);
  let busy = $state(null); // Schlüssel des Starts, der gerade läuft
  let note = $state('');
  // Auftrag geschickt, der Sauger hat noch nicht reagiert: nicht gleich noch einmal starten
  let waiting = $state(false);
  $effect(() => {
    if (doing) waiting = false;
  });
  const canStart = $derived(
    control && reachable && !running && !busy && !waiting && doing !== 'preparing' && doing !== 'stale'
  );

  const toggleRoom = (id) =>
    (selected = selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  async function start(key, what, ids, options = {}) {
    busy = key;
    note = '';
    try {
      await startClean(robot, ids, options);
      note = t('{what} gestartet – er bereitet sich erst in der Station vor.', { what });
      waiting = true;
      setTimeout(() => (waiting = false), 60_000);
      if (key === 'rooms') selected = [];
    } catch (e) {
      if (e instanceof Unauthorized) session.user = null;
      else toast(e.message);
    } finally {
      busy = null;
    }
  }

  const progress = $derived(num(v('cleaning_progress')));
  const sub = $derived(
    [
      ACTIVITY[doing] ?? label(status),
      current != null && nameOf(current),
      running && progress != null && `${fmt(progress, 0)} %`,
      t('Akku {a} %', { a: fmt(attr(VAC, 'battery') ?? num(v('battery_level')), 0) })
    ]
      .filter(Boolean)
      .join(' · ')
  );
  const selectedNames = $derived(rooms.filter((r) => selected.includes(r.id)).map((r) => r.name));
</script>

<div class="ctl">
  <span class="ico tone-{running || doing === 'preparing' ? 'green' : doing === 'error' ? 'red' : 'off'}"><Icon path={i.mdiRobotVacuum} /></span>
  <div>
    <div class="name">{robot.name}</div>
    <div class="sub">{sub}</div>
  </div>
  <span></span>
  <div class="wide seg vac" role="group" aria-label={t('Staubsauger steuern')}>
    {#if status === 'paused'}
      <button onclick={() => call('vacuum', 'start', VAC)}><Icon path={i.mdiPlay} /> {t('Weiter')}</button>
    {:else}
      <button onclick={() => call('vacuum', 'pause', VAC)} disabled={!running}><Icon path={i.mdiPause} /> {t('Pause')}</button>
    {/if}
    <button onclick={() => call('vacuum', 'stop', VAC)} aria-label={t('Stopp')}><Icon path={i.mdiStop} /></button>
    <button onclick={() => call('vacuum', 'return_to_base', VAC)} aria-label={t('Zur Station')}><Icon path={i.mdiHome} /></button>
    <button onclick={() => call('vacuum', 'locate', VAC)} aria-label={t('Finden')}><Icon path={i.mdiCrosshairsGps} /></button>
  </div>
</div>

<h3 class="label">{t('Schnellstart')}</h3>
<div class="presets">
  {#each robot.presets as p (p.key)}
    {@const ids = presetRooms(p, rooms)}
    <button class="preset" disabled={!canStart || (ids && !ids.length)} onclick={() => start(p.key, p.label, ids, p.options)}>
      <span class="pi"><Icon path={p.icon} /></span>
      <span class="pl">{p.label}</span>
      <span class="ps">{busy === p.key ? t('Startet …') : p.sub}</span>
    </button>
  {/each}
</div>
<p class="muted small base">{t('Immer: {base}', { base: robot.base })}</p>

<h3 class="label">{t('Räume')}</h3>
{#if session.perms?.camera}
  <VacuumMap map={robot.map} {rooms} {selected} ontoggle={toggleRoom} {current} disabled={!control} />
{/if}
<div class="rooms" role="group" aria-label={t('Räume auswählen')}>
  {#each rooms as r (r.id)}
    {@const on = selected.includes(r.id)}
    <button class="room" class:on aria-pressed={on} disabled={!control} onclick={() => toggleRoom(r.id)}>
      {#if on}<Icon path={i.mdiCheck} />{/if}
      {r.name}
    </button>
  {:else}
    <p class="muted small">{t('Keine Räume – die Karte des Saugers fehlt gerade.')}</p>
  {/each}
</div>
<div class="go">
  <button onclick={() => (selected = rooms.map((r) => r.id))} disabled={!control || !rooms.length}>{t('Alle')}</button>
  <button onclick={() => (selected = [])} disabled={!selected.length}>{t('Keine')}</button>
  <button
    class="primary"
    disabled={!canStart || !selected.length}
    onclick={() => start('rooms', selectedNames.join(', '), selected)}
  >
    <Icon path={i.mdiPlay} />
    {busy === 'rooms' ? t('Startet …') : selected.length ? t('{length} {a} putzen', { length: selected.length, a: selected.length === 1 ? t('Raum') : t('Räume') }) : t('Räume wählen')}
  </button>
</div>
{#if note}<p class="muted small" role="status">{note}</p>{/if}
{#if running}<p class="muted small">{t('Neuer Start erst, wenn er wieder in der Station ist oder gestoppt wurde.')}</p>{/if}
{#if doing === 'preparing'}<p class="muted small">{t('Auftrag ist angekommen, er macht sich in der Station fertig (Mopp, Wasser) und fährt gleich los.')}</p>{/if}
{#if doing === 'stale'}
  <p class="muted small">
    {t('Keine Meldung seit {a} – Home Assistant hat die Verbindung zum Sauger verloren und zeigt noch den alten Stand. In der Dreame-App prüfen; starten geht erst wieder, wenn er sich meldet.', { a: fmtDateTime(entity(VAC)?.last_updated) })}
  </p>
{/if}

<Values items={[
  { entity: v('current_room'), label: t('Raum'), format: (_, s) => roomName(s, robot.names) },
  { entity: v('cleaned_area'), label: t('Fläche'), digits: 0 },
  { entity: v('cleaning_time'), label: t('Dauer'), digits: 0 },
  { entity: v('error'), label: t('Fehler') },
  { entity: v('detergent_left'), label: t('Reiniger'), digits: 0 },
  { entity: v('main_brush_left'), label: t('Hauptbürste'), digits: 0 },
  { entity: v('filter_left'), label: t('Filter'), digits: 0 }
]} />

<style>
  .vac { display: flex; width: 100%; }
  .vac button { flex: 1; display: inline-flex; justify-content: center; align-items: center; gap: 0.3rem; }
  h3.label { margin: 0.9rem 0 0.35rem; font-weight: 600; }
  .presets { display: grid; grid-template-columns: repeat(2, 1fr); gap: 0.5rem; }
  .preset {
    display: grid;
    grid-template-columns: auto 1fr;
    column-gap: 0.5rem;
    align-items: center;
    text-align: left;
    padding: 0.6rem 0.7rem;
  }
  .pi { grid-row: 1 / 3; color: var(--accent); display: inline-grid; }
  .pi :global(svg) { width: 1.4rem; height: 1.4rem; }
  .pl { font-weight: 680; font-stretch: 94%; }
  .ps { color: var(--muted); font-size: 0.78rem; font-weight: 500; line-height: 1.25; }
  .base { margin: 0.4rem 0 0; }
  .rooms { display: flex; flex-wrap: wrap; gap: 0.4rem; margin-top: 0.6rem; }
  .room {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    padding: 0.3rem 0.7rem;
    border-color: var(--rule);
    border-radius: 999px;
    font-size: 0.87rem;
    font-weight: 580;
  }
  .room.on { background: var(--chapter); border-color: var(--chapter); color: var(--on-chapter); }
  .room :global(svg) { width: 0.95rem; height: 0.95rem; margin-left: -0.2rem; }
  .go { display: flex; flex-wrap: wrap; gap: 0.5rem; margin-top: 0.6rem; }
  .go .primary { flex: 1; display: inline-flex; justify-content: center; align-items: center; gap: 0.35rem; min-width: 12rem; }
  .go .primary :global(svg) { width: 1.1rem; height: 1.1rem; }
</style>
