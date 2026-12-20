<script>
  import { t } from '$lib/i18n.svelte.js';
  // UV-Index auf der WHO-Skala (0–11+): fünf Stufen, Marke beim aktuellen Wert
  import { fmt } from '$lib/format.js';
  import { UV_LEVELS, uvLevel } from '$lib/weather.js';

  let { uv = null } = $props();

  const MAX = 12;
  const level = $derived(uvLevel(uv));
  const pos = $derived(uv == null ? null : (Math.min(uv, MAX) / MAX) * 100);
</script>

<div class="uv">
  <div class="head">
    <span class="value">{fmt(uv, 1)}</span>
    {#if level}
      <span class="name"><i style="background: {level.color}"></i>{level.name}</span>
      <span class="small muted">{level.tip}</span>
    {/if}
  </div>
  <div class="scale" role="img" aria-label={t('UV-Index {a}, {b}', { a: fmt(uv, 1), b: level?.name ?? 'unbekannt' })}>
    {#each UV_LEVELS as l}
      <span style="flex: {Math.min(l.to, MAX) - l.from}; background: {l.color}" class:dim={level && level !== l}></span>
    {/each}
    {#if pos != null}<b style="left: {pos}%"></b>{/if}
  </div>
  <div class="ticks small muted"><span>0</span><span>3</span><span>6</span><span>8</span><span>11+</span></div>
</div>

<style>
  .head { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0.3rem 0.7rem; }
  .head .value { margin: 0; }
  .name { display: inline-flex; align-items: center; gap: 0.35rem; font-weight: 650; font-stretch: 92%; }
  .name i { width: 0.7rem; height: 0.7rem; border-radius: 1px; }
  .scale { position: relative; display: flex; gap: 2px; height: 8px; margin-top: 0.55rem; }
  .scale span { border-radius: 1px; transition: opacity 0.3s; }
  .scale span.dim { opacity: 0.3; }
  .scale b {
    position: absolute; top: -4px; width: 4px; height: 16px; margin-left: -2px;
    background: var(--text); border: 1px solid var(--surface); border-radius: 1px;
    transition: left 0.6s var(--ease-out);
  }
  /* Beschriftung an den Stufengrenzen 0, 3, 6, 8, 11 von 12 */
  .ticks { position: relative; height: 1.1rem; margin-top: 0.15rem; }
  .ticks span { position: absolute; transform: translateX(-50%); font-variant-numeric: tabular-nums; }
  .ticks span:nth-child(1) { left: 0; transform: none; }
  .ticks span:nth-child(2) { left: 25%; }
  .ticks span:nth-child(3) { left: 50%; }
  .ticks span:nth-child(4) { left: 66.67%; }
  .ticks span:nth-child(5) { left: 91.67%; }
</style>
