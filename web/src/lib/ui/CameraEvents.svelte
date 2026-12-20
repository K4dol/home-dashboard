<script>
  import { t } from '$lib/i18n.svelte.js';
  // Standbilder der Erkennungen (Person, Fahrzeug) eines Tages: Heute, Gestern oder ein Datum.
  // Erst 8 Bilder, dann je 8 mehr. Ein Tippen vergrößert; mit onplay springt die Wiedergabe
  // zur Aufnahme dieser Zeit.
  import { fmtClock, fmtDate } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import { load } from '$lib/session.svelte.js';
  import Icon from './Icon.svelte';

  let { onplay = null, refreshKey = 0 } = $props();

  const KINDS = { person: [t('Person'), i.mdiAccount], vehicle: [t('Fahrzeug'), i.mdiCar] };
  const STEP = 8;

  let events = $state([]);
  let error = $state('');
  let loaded = $state(false);
  let filter = $state('');
  let now = $state(Date.now());
  let day = $state(dayKey(new Date()));
  let shown = $state(STEP);
  let open = $state(null);
  let dialog = $state();

  async function refresh() {
    try {
      // Nur der Eingang; Standbilder der Babykamera zeigt deren Verlauf
      events = (await load('/camera/events')).filter((e) => e.kind in KINDS);
      now = Date.now();
      error = '';
    } catch (e) {
      error = e.message;
    }
    loaded = true;
  }

  $effect(() => {
    refreshKey;
    refresh();
    const timer = setInterval(refresh, 60000);
    return () => clearInterval(timer);
  });

  // Tag als YYYY-MM-DD in Ortszeit (wie <input type="date">)
  function dayKey(d) {
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  }
  const today = $derived(dayKey(new Date(now)));
  const yesterday = $derived(dayKey(new Date(now - 86400000)));
  const oldest = $derived(events.length ? dayKey(new Date(events.at(-1).time)) : today);

  function pick(d) {
    day = d || today;
    shown = STEP;
  }

  function dayLabel(iso) {
    const d = dayKey(new Date(iso));
    if (d === today) return t('Heute');
    if (d === yesterday) return t('Gestern');
    return fmtDate(new Date(`${d}T12:00`));
  }

  const ofDay = $derived(events.filter((e) => dayKey(new Date(e.time)) === day));
  const list = $derived(filter ? ofDay.filter((e) => e.kind === filter) : ofDay);

  function show(e) {
    open = e;
    dialog.showModal();
  }
</script>

<div class="filters">
  <div class="seg" role="group" aria-label={t('Tag')}>
    <button aria-pressed={day === today} onclick={() => pick(today)}>{t('Heute')}</button>
    <button aria-pressed={day === yesterday} onclick={() => pick(yesterday)}>{t('Gestern')}</button>
  </div>
  <input
    type="date"
    class="date num"
    class:active={day !== today && day !== yesterday}
    value={day}
    min={oldest}
    max={today}
    onchange={(ev) => pick(ev.currentTarget.value)}
    aria-label={t('Datum')}
  />
  <div class="seg" role="group" aria-label={t('Erkennungen filtern')}>
    {#each [['', t('Alle')], ['person', t('Personen')], ['vehicle', t('Fahrzeuge')]] as [value, text] (value)}
      <button aria-pressed={filter === value} onclick={() => ((filter = value), (shown = STEP))}>{text}</button>
    {/each}
  </div>
</div>

{#if error}
  <p class="problem small">{t('Erkennungen nicht geladen: {error}', { error })}</p>
{:else if loaded && !list.length}
  <p class="empty">
    {#if !events.length}
      {t('Noch nichts erkannt. Ab jetzt landet hier bei jeder Person oder jedem Fahrzeug ein Standbild.')}
    {:else if ofDay.length}
      {t('Keine solchen Erkennungen an diesem Tag.')}
    {:else}
      {t('{a} nichts erkannt.', { a: dayLabel(`${day}T12:00`) })}{#if day < oldest} {t('Standbilder gibt es ab {a}.', { a: fmtDate(new Date(`${oldest}T12:00`)) })}{/if}
    {/if}
  </p>
{:else if loaded}
  <p class="muted small count">{list.length} {list.length === 1 ? t('Erkennung') : t('Erkennungen')}</p>
  <ul class="grid">
    {#each list.slice(0, shown) as e (e.name)}
      {@const [text, icon] = KINDS[e.kind] ?? [e.kind, i.mdiHelp]}
      <li>
        <button class="shot" onclick={() => show(e)} aria-label={t('{text} um {a} Uhr', { text, a: fmtClock(e.time) })}>
          <img src="/api/camera/events/{e.name}" alt="" loading="lazy" decoding="async" />
          <span class="meta"><Icon path={icon} /><span class="num">{fmtClock(e.time)}</span></span>
        </button>
      </li>
    {/each}
  </ul>
  {#if list.length > shown}
    <button class="more" onclick={() => (shown += STEP)}>{t('Mehr laden ({a})', { a: list.length - shown })}</button>
  {/if}
{/if}

<dialog bind:this={dialog} onclose={() => (open = null)} onclick={(ev) => ev.target === dialog && dialog.close()}>
  {#if open}
    {@const [text] = KINDS[open.kind] ?? [open.kind]}
    <img src="/api/camera/events/{open.name}" alt={t('{text} um {a} Uhr', { text, a: fmtClock(open.time) })} />
    <div class="spread foot">
      <div><b>{text}</b> <span class="muted">{t('· {a}, {b} Uhr', { a: dayLabel(open.time), b: fmtClock(open.time) })}</span></div>
      <div class="row">
        {#if onplay}
          <button class="primary" onclick={() => (onplay(open.time), dialog.close())}>
            <Icon path={i.mdiPlay} /> {t('Aufnahme')}
          </button>
        {/if}
        <button onclick={() => dialog.close()}>{t('Schließen')}</button>
      </div>
    </div>
  {/if}
</dialog>

<style>
  .filters { display: flex; flex-wrap: wrap; gap: 0.4rem; align-items: center; margin-bottom: 0.6rem; }
  .filters button { padding-inline: 0.8rem; font-size: 0.85rem; }
  .date { font-size: 0.85rem; padding-block: 0; align-self: stretch; }
  .date.active { background: var(--chapter); color: var(--on-chapter); border-color: var(--chapter); font-weight: 650; }
  .count { margin: 0 0 0.35rem; }
  .grid { list-style: none; margin: 0; padding: 0; display: grid; gap: 0.4rem; grid-template-columns: repeat(auto-fill, minmax(9.5rem, 1fr)); }
  .shot { position: relative; display: block; width: 100%; padding: 0; border: none; border-radius: 3px; overflow: hidden; aspect-ratio: 16 / 9; background: var(--sunk); }
  .shot img { display: block; width: 100%; height: 100%; object-fit: cover; }
  .meta {
    position: absolute; left: 0.3rem; bottom: 0.3rem; display: inline-flex; gap: 0.25rem; align-items: center;
    background: rgb(0 0 0 / 0.6); color: #fff; border-radius: 3px; padding: 0.1rem 0.4rem; font-size: 0.75rem; font-weight: 650;
  }
  .meta :global(svg) { width: 0.9rem; height: 0.9rem; }
  .more { margin-top: 0.6rem; width: 100%; }

  dialog { width: min(960px, calc(100vw - 2rem)); padding: 0; border: 1px solid var(--rule); border-radius: var(--radius); background: var(--surface); color: var(--text); }
  dialog::backdrop { background: rgb(0 0 0 / 0.7); }
  dialog img { display: block; width: 100%; height: auto; background: #000; }
  .foot { padding: 0.6rem 0.8rem; flex-wrap: wrap; }
  .foot button { display: inline-flex; align-items: center; gap: 0.35rem; }
  .foot :global(svg) { width: 1.1rem; height: 1.1rem; }
</style>
