<script>
  import { t } from '$lib/i18n.svelte.js';
  // 24-Stunden-Zeitleiste eines Tages: eine Zeile je Bereich, ein Punkt je Meldung.
  // Farben = Bereichsfarben (wie die Reiter), die Zeilenbeschriftung ist die Legende.
  import { fmtClock } from '$lib/format.js';
  import { areas } from '$lib/pages.js';

  /** items: [{ id, time, title, area }], day: 'YYYY-MM-DD', onpick(id) */
  let { items, day, onpick } = $props();

  const start = $derived(new Date(`${day}T00:00:00`));
  const end = $derived(new Date(start.getFullYear(), start.getMonth(), start.getDate() + 1));
  // Sommerzeit-Wechsel: Tage mit 23 oder 25 Stunden
  const span = $derived(end - start);
  const pos = (t) => Math.min(100, Math.max(0, ((new Date(t) - start) / span) * 100));

  const lanes = $derived(
    areas
      .map((a) => ({ ...a, items: items.filter((x) => x.area.id === a.id) }))
      .filter((a) => a.items.length)
  );

  let now = $state(Date.now());
  $effect(() => {
    const timer = setInterval(() => (now = Date.now()), 60_000);
    return () => clearInterval(timer);
  });
  const nowPos = $derived(now >= +start && now < +end ? pos(now) : null);

  const HOURS = [0, 6, 12, 18, 24];
</script>

<div class="timeline" role="group" aria-label={t('Zeitleiste der Meldungen')}>
  {#each lanes as lane (lane.id)}
    <div class="lane">
      <span class="name" style:color="var(--{lane.id}-ink)">{lane.label}</span>
      <div class="track">
        {#each HOURS.slice(1, -1) as h (h)}<span class="grid" style:left="{(h / 24) * 100}%"></span>{/each}
        {#if nowPos != null}<span class="now" style:left="{nowPos}%"></span>{/if}
        {#each lane.items as x (x.id)}
          <button
            class="dot"
            style:left="{pos(x.time)}%"
            style:background="var(--{lane.id})"
            title="{fmtClock(x.time)} {x.title}"
            aria-label={t('{a} Uhr: {title}', { a: fmtClock(x.time), title: x.title })}
            onclick={() => onpick(x.id)}
          ></button>
        {/each}
      </div>
    </div>
  {/each}
  <div class="lane axis" aria-hidden="true">
    <span class="name"></span>
    <div class="track">
      {#each HOURS as h (h)}
        <span class="tick" class:first={h === 0} class:last={h === 24} style:left="{(h / 24) * 100}%">{h}</span>
      {/each}
    </div>
  </div>
</div>

<style>
  .timeline { display: grid; gap: 0.15rem; margin: 0.25rem 0 0.75rem; }
  .lane { display: grid; grid-template-columns: 4.6rem 1fr; align-items: center; gap: 0.5rem; }
  .name { font-size: 0.75rem; font-weight: 650; font-stretch: 92%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .track { position: relative; height: 1.5rem; border-bottom: 1px solid var(--rule); }
  .axis .track { height: 1rem; border: none; }
  .grid { position: absolute; top: 0; bottom: 0; border-left: 1px dashed var(--rule); }
  .now { position: absolute; top: -0.1rem; bottom: -0.1rem; border-left: 2px solid var(--muted); }
  .dot {
    position: absolute; top: 50%;
    width: 0.8rem; height: 0.8rem; min-height: 0; min-width: 0; padding: 0;
    transform: translate(-50%, -50%);
    border-radius: 50%; border: 2px solid var(--surface);
    cursor: pointer;
  }
  .dot:hover, .dot:focus-visible { transform: translate(-50%, -50%) scale(1.35); z-index: 1; }
  /* Größere Tippfläche ohne größeren Punkt */
  .dot::after { content: ''; position: absolute; inset: -0.45rem; }
  .tick { position: absolute; top: 0; transform: translateX(-50%); font-size: 0.68rem; color: var(--muted); font-variant-numeric: tabular-nums; }
  .tick.first { transform: none; }
  .tick.last { transform: translateX(-100%); }
</style>
