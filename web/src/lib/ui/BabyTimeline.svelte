<script>
  import { t } from '$lib/i18n.svelte.js';
  // Verlauf der Babykamera: jede Erkennung (Geschrei, Bewegung …) aus dem HA-Verlauf mit Uhrzeit,
  // „vor …“ und Dauer – auch die, zu denen keine Meldung kam (Pause, Babyphone aus).
  // compact: nur die letzten `limit` Einträge ohne Filter (Zuhause).
  import { fmtAgo, fmtClock, fmtDate } from '$lib/format.js';
  import { st } from '$lib/ha.svelte.js';
  import * as i from '$lib/icons.js';
  import { load } from '$lib/session.svelte.js';
  import { babyDetect, babyKinds, detections, fmtSpan } from '$lib/babycam.js';
  import Icon from './Icon.svelte';

  let { compact = false, limit = 5 } = $props();

  // Erst 5, „Mehr laden“ holt je 5 weitere – sonst wird es am Handy zu lang
  const STEP = 5;
  const RANGES = [
    [24, '24 h'],
    [72, t('3 Tage')],
    [168, t('7 Tage')]
  ];

  let hours = $state(24);
  let filter = $state('');
  let shown = $state(STEP);
  let list = $state([]);
  let shots = $state([]);
  let loaded = $state(false);
  let error = $state('');
  let now = $state(Date.now());

  const ids = $derived(babyDetect().map((d) => d.id));
  const meta = (id) => babyKinds().find((d) => d.id === id);

  async function refresh() {
    if (!ids.length) return;
    try {
      const h = await load(`/history?entity_id=${ids.join(',')}&hours=${hours}`);
      list = detections(h, ids);
      now = Date.now();
      error = '';
    } catch (e) {
      error = e.message;
    }
    loaded = true;
    if (!compact) {
      // Standbilder gibt es nur zu verschickten Meldungen; fehlen sie, bleibt der Verlauf gleich
      load('/camera/events')
        .then((ev) => (shots = ev.filter((e) => e.kind.startsWith('baby_'))))
        .catch(() => {});
    }
  }

  // Neu laden: jede Minute, beim Wechsel des Zeitraums und kurz nach jeder neuen Erkennung
  const signal = $derived(ids.map((id) => st(id)).join());
  $effect(() => {
    hours;
    ids.length;
    refresh();
    const timer = setInterval(refresh, 60_000);
    return () => clearInterval(timer);
  });
  $effect(() => {
    signal;
    const t = setTimeout(refresh, 3000);
    return () => clearTimeout(t);
  });

  const filtered = $derived(filter ? list.filter((e) => e.id === filter) : list);
  const visible = $derived(compact ? filtered.slice(0, limit) : filtered.slice(0, shown));

  // Einträge nach Tagen
  const dayKey = (t) => new Date(t).toDateString();
  function dayLabel(ts) {
    const d = dayKey(ts);
    if (d === dayKey(now)) return t('Heute');
    if (d === dayKey(now - 864e5)) return t('Gestern');
    return fmtDate(ts);
  }
  const groups = $derived.by(() => {
    const out = [];
    for (const e of visible) {
      const label = dayLabel(e.start);
      if (out.at(-1)?.label !== label) out.push({ label, items: [] });
      out.at(-1).items.push(e);
    }
    return out;
  });

  // Zusammenfassung des Zeitraums: „4 × Geschrei · 12 × Bewegung“
  const counts = $derived(
    babyDetect()
      .map((d) => [d, list.filter((e) => e.id === d.id).length])
      .filter(([, n]) => n)
  );

  const shotFor = (e) => shots.find((s) => s.kind === meta(e.id)?.kind && Math.abs(Date.parse(s.time) - e.start) < 30_000);

  let dialog = $state();
  let open = $state(null);
  function show(s, e) {
    open = { ...s, text: meta(e.id)?.event, start: e.start };
    dialog.showModal();
  }
</script>

{#if !ids.length}
  <p class="empty">{t('Die Babykamera ist in Home Assistant noch nicht eingebunden.')}</p>
{:else}
  {#if !compact}
    <div class="filters">
      <div class="seg" role="group" aria-label={t('Zeitraum')}>
        {#each RANGES as [h, text] (h)}
          <button aria-pressed={hours === h} onclick={() => ((hours = h), (shown = STEP))}>{text}</button>
        {/each}
      </div>
      <div class="seg" role="group" aria-label={t('Erkennungen filtern')}>
        <button aria-pressed={!filter} onclick={() => ((filter = ''), (shown = STEP))}>{t('Alle')}</button>
        {#each babyDetect() as d (d.id)}
          <button aria-pressed={filter === d.id} onclick={() => ((filter = d.id), (shown = STEP))}>{d.label}</button>
        {/each}
      </div>
    </div>
    {#if counts.length}
      <p class="sum small">
        {#each counts as [d, n], k (d.id)}{k ? ' · ' : ''}<b class="num">{n} ×</b> {d.label}{/each}
        <span class="muted">· {RANGES.find(([h]) => h === hours)[1]}</span>
      </p>
    {/if}
  {/if}

  {#if error}
    <p class="problem small">{t('Verlauf nicht geladen: {error}', { error })}</p>
  {:else if loaded && !visible.length}
    <p class="empty">{filter ? t('Keine solchen Erkennungen') : t('Nichts erkannt')} {compact || hours === 24 ? t('in den letzten 24 Stunden') : t('in den letzten {a} Tagen', { a: hours / 24 })}.</p>
  {:else}
    {#each groups as g (g.label)}
      {#if !compact}<h3 class="day">{g.label}</h3>{/if}
      <ol class="list">
        {#each g.items as e (`${e.id}-${e.start}`)}
          {@const d = meta(e.id)}
          {@const shot = compact ? null : shotFor(e)}
          <li class:live={!e.end}>
            <span class="ico tone-{d.tone}"><Icon path={d.icon} /></span>
            <div class="txt">
              <span class="what">{d.event}</span>
              <span class="when small">
                <span class="num">{fmtAgo(e.start)} · {compact && dayLabel(e.start) !== t('Heute') ? `${dayLabel(e.start)}, ` : ''}{t('{time} Uhr', { time: fmtClock(e.start) })}</span>
                {#if e.end}<span class="muted"> · {fmtSpan(e.end - e.start)}</span>{:else}<b class="now"> {t('· gerade')}</b>{/if}
              </span>
            </div>
            {#if shot}
              <button class="shot" onclick={() => show(shot, e)} aria-label={t('Standbild {a} Uhr', { a: fmtClock(e.start) })}>
                <img src="/api/camera/events/{shot.name}" alt="" loading="lazy" decoding="async" />
              </button>
            {/if}
          </li>
        {/each}
      </ol>
    {/each}
    {#if !compact && filtered.length > shown}
      <button class="more" onclick={() => (shown += STEP)}>{t('Mehr laden ({a})', { a: filtered.length - shown })}</button>
    {/if}
  {/if}
{/if}

<dialog bind:this={dialog} onclose={() => (open = null)} onclick={(ev) => ev.target === dialog && dialog.close()}>
  {#if open}
    <img src="/api/camera/events/{open.name}" alt={t('{text} um {a} Uhr', { text: open.text, a: fmtClock(open.start) })} />
    <div class="spread foot">
      <div><b>{open.text}</b> <span class="muted">{t('· {a}, {b} Uhr', { a: dayLabel(open.start), b: fmtClock(open.start) })}</span></div>
      <button onclick={() => dialog.close()}>{t('Schließen')}</button>
    </div>
  {/if}
</dialog>

<style>
  .filters { display: flex; flex-wrap: wrap; gap: 0.4rem; margin-bottom: 0.6rem; }
  .filters button { padding-inline: 0.8rem; font-size: 0.85rem; }
  .sum { margin: 0 0 0.4rem; }
  .day {
    margin: 0.7rem 0 0.1rem; font-size: 0.7rem; font-weight: 700; letter-spacing: 0.08em;
    text-transform: uppercase; color: var(--muted);
  }
  .list { list-style: none; margin: 0; padding: 0; }
  .list li { display: grid; grid-template-columns: auto 1fr auto; gap: 0.7rem; align-items: center; padding: 0.45rem 0; }
  .list li + li { border-top: 1px solid var(--rule); }
  .list .ico { width: 2rem; height: 2rem; }
  .list .ico :global(svg) { width: 1.15rem; height: 1.15rem; }
  .txt { display: grid; min-width: 0; line-height: 1.25; }
  .what { font-weight: 640; font-stretch: 94%; }
  .when { color: var(--text); }
  .live .what, .now { color: var(--red); }
  .shot { padding: 0; border: none; border-radius: 3px; overflow: hidden; width: 4.5rem; aspect-ratio: 16 / 9; background: var(--sunk); min-height: 0; }
  .shot img { display: block; width: 100%; height: 100%; object-fit: cover; }
  .more { margin-top: 0.6rem; width: 100%; }

  dialog { width: min(960px, calc(100vw - 2rem)); padding: 0; border: 1px solid var(--rule); border-radius: var(--radius); background: var(--surface); color: var(--text); }
  dialog::backdrop { background: rgb(0 0 0 / 0.7); }
  dialog img { display: block; width: 100%; height: auto; background: #000; }
  .foot { padding: 0.6rem 0.8rem; flex-wrap: wrap; }
</style>
