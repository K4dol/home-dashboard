<script>
  import { t } from '$lib/i18n.svelte.js';
  // Vorhersage über weather.get_forecasts: Tage mit Min/Max-Balken oder Stunden als Leiste
  import { load } from '$lib/session.svelte.js';
  import { fmt, fmtClock, fmtWeekday, label } from '$lib/format.js';
  import { weatherIcon } from '$lib/weather.js';
  import Icon from './Icon.svelte';

  let { entity, kind = 'daily', days = 7, hours = 24 } = $props();

  let rows = $state([]);
  let error = $state('');

  async function refresh() {
    try {
      const list = await load(`/forecast/${entity}?type=${kind}`);
      rows = list.slice(0, kind === 'daily' ? days : hours);
      error = '';
    } catch (e) {
      error = e.message;
    }
  }
  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 30 * 60000);
    return () => clearInterval(timer);
  });

  const lo = $derived(Math.min(...rows.map((r) => r.templow ?? r.temperature)));
  const hi = $derived(Math.max(...rows.map((r) => r.temperature)));
  const pos = (v) => ((v - lo) / (hi - lo || 1)) * 100;
</script>

{#if error}
  <p class="problem small">{t('Vorhersage nicht geladen: {error}', { error })}</p>
{:else if kind === 'daily'}
  <div class="days">
    {#each rows as r}
      <div class="day">
        <span class="wd">{fmtWeekday(r.datetime)}</span>
        <span class="ic" title={label(r.condition)}><Icon path={weatherIcon(r.condition)} label={label(r.condition)} /></span>
        <span class="rain muted">{r.precipitation ? `${fmt(r.precipitation, 1)} mm` : ''}</span>
        <span class="t lo muted">{fmt(r.templow, 0)}°</span>
        <span class="range"><span style="left: {pos(r.templow ?? r.temperature)}%; right: {100 - pos(r.temperature)}%"></span></span>
        <span class="t">{fmt(r.temperature, 0)}°</span>
      </div>
    {/each}
  </div>
{:else}
  <div class="hours table-wrap">
    {#each rows as r}
      <div class="hour">
        <span class="muted small">{fmtClock(r.datetime)}</span>
        <Icon path={weatherIcon(r.condition)} label={label(r.condition)} />
        <b>{fmt(r.temperature, 0)}°</b>
        <span class="muted small">{r.precipitation ? `${fmt(r.precipitation, 1)}` : ' '}</span>
      </div>
    {/each}
  </div>
{/if}

<style>
  .days { display: grid; gap: 0.15rem; }
  .day { display: grid; grid-template-columns: 2.4rem 1.8rem 3.6rem 2rem 1fr 2rem; align-items: center; gap: 0.5rem; padding: 0.3rem 0; font-variant-numeric: tabular-nums; }
  .wd { font-weight: 600; }
  .ic :global(svg), .hour :global(svg) { width: 1.5rem; height: 1.5rem; color: var(--accent); }
  .rain { font-size: 0.8rem; }
  .t { text-align: right; font-weight: 650; }
  .range { position: relative; height: 0.4rem; border-radius: 1px; background: var(--sunk); }
  .range span { position: absolute; top: 0; bottom: 0; border-radius: 1px; background: linear-gradient(to right, var(--s1), var(--s4)); }
  .hours { display: flex; gap: 0.25rem; overflow-x: auto; padding-bottom: 0.25rem; }
  .hour { display: grid; justify-items: center; gap: 0.2rem; min-width: 3.2rem; padding: 0.35rem 0; font-variant-numeric: tabular-nums; }
</style>
