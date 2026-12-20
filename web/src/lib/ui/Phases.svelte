<script>
  import { t } from '$lib/i18n.svelte.js';
  // Last je Phase (Victron GX): Verbrauch, Netz und Spannung jetzt, Schieflast und der Verlauf
  // der Verbrauchsleistung je Phase
  import { num } from '$lib/ha.svelte.js';
  import { items } from '$lib/config.svelte.js';
  import { fmt, fmtW } from '$lib/format.js';
  import HistoryChart from './HistoryChart.svelte';

  const PH = $derived(items('energy', 'phases').map((p, k) => ({ n: k + 1, load: p.load, grid: p.grid, volt: p.voltage })));

  const loads = $derived(PH.map((p) => num(p.load) ?? 0));
  const top = $derived(Math.max(1000, ...loads));
  const skew = $derived(Math.max(...loads) - Math.min(...loads));
</script>

<div class="phases" role="list">
  {#each PH as p, k}
    {@const grid = num(p.grid)}
    <div class="ph" role="listitem">
      <span class="n">L{p.n}</span>
      <div class="bar" aria-hidden="true"><span style="width: {(loads[k] / top) * 100}%; background: var(--s{k + 1})"></span></div>
      <span class="w">{fmtW(loads[k])}</span>
      <span class="small muted meta">
        {t('Netz {a} · {b} V', { a: grid == null ? '–' : `${grid < 0 ? '−' : ''}${fmtW(Math.abs(grid))}`, b: fmt(num(p.volt), 1) })}
      </span>
    </div>
  {/each}
</div>
<p class="small muted note">{t('Schieflast jetzt {a}. Netz negativ = Einspeisung auf der Phase.', { a: fmtW(skew) })}</p>
<h3 class="label sub">{t('Verbrauch je Phase (24 h)')}</h3>
<HistoryChart hours={24} source="statistics" period="5minute" unit="W" digits={0} height={150}
  label={t('Verbrauchsleistung je Phase, 24 Stunden')}
  items={PH.map((p, k) => ({ entity: p.load, name: `L${p.n}`, color: `var(--s${k + 1})` }))} />

<style>
  .phases { display: grid; gap: 0.55rem; margin: 0.2rem 0 0.3rem; }
  .ph { display: grid; grid-template-columns: 1.8rem 1fr auto; grid-template-rows: auto auto; column-gap: 0.6rem; align-items: center; }
  .n { font-weight: 680; font-stretch: 88%; }
  .bar { height: 0.55rem; background: var(--sunk); border-radius: 1px; overflow: hidden; }
  .bar span { display: block; height: 100%; transition: width 0.4s var(--ease-out); }
  .w { font-weight: 680; font-stretch: 88%; font-variant-numeric: tabular-nums; min-width: 4.5rem; text-align: right; }
  .meta { grid-column: 2 / -1; font-variant-numeric: tabular-nums; }
  .note { margin: 0.2rem 0 0; }
  h3.sub { margin: 0.9rem 0 0.2rem; font-weight: 600; }
</style>
