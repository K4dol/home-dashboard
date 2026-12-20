<script>
  import { t } from '$lib/i18n.svelte.js';
  // Wärmeleistung aus Durchfluss × Spreizung, dazu die elektrische Leistung und die Arbeitszahl
  // in diesem Moment; Verlauf beider Leistungen und des Heizstabs (steckt im Strom mit drin)
  import { isOn, num, unit, watts } from '$lib/ha.svelte.js';
  import { ent } from '$lib/config.svelte.js';
  import { heatPowerKw } from '$lib/heat.js';
  import { combine, meanBuckets } from '$lib/stats.js';
  import { fmt, fmtW } from '$lib/format.js';
  import { load } from '$lib/session.svelte.js';
  import Chart from './Chart.svelte';

  let { hours = 24 } = $props();

  const H = (role) => ent('heating', role);
  const FLOW = $derived(H('flow'));
  const SUPPLY = $derived(H('supply'));
  const RET = $derived(H('return'));
  const POWER = $derived(H('power'));
  const RUNNING = $derived(H('compressor'));
  const ADD = $derived(H('aux_power'));

  const heat = $derived(heatPowerKw(num(FLOW), num(SUPPLY), num(RET)));
  const power = $derived(watts(POWER));
  // Arbeitszahl nur bei laufendem Verdichter, sonst teilt man Pumpenstrom durch Restwärme
  const cop = $derived(isOn(RUNNING) && heat > 0 && power > 200 ? (heat * 1000) / power : null);

  let series = $state([]);
  let range = $state({ start: null, end: null });
  let error = $state('');

  async function refresh() {
    try {
      const h = await load(`/history?entity_id=${[FLOW, SUPPLY, RET, POWER, ADD].join(',')}&hours=${hours}`);
      const pts = (id) =>
        (h[id] ?? []).map((p) => ({ t: Date.parse(p.t), v: parseFloat(p.s) })).filter((p) => Number.isFinite(p.v));
      const end = Date.now();
      const start = end - hours * 36e5;
      const src = { flow: pts(FLOW), supply: pts(SUPPLY), ret: pts(RET), power: pts(POWER), add: pts(ADD) };
      // Minutenraster, dann 10-Minuten-Mittel: die Umwälzpumpe taktet im Minutentakt
      const heatPts = combine(src, 6e4, (c) => heatPowerKw(c.flow, c.supply, c.ret), start, end);
      const powerPts = combine({ power: src.power }, 6e4, (c) => (c.power == null ? null : unit(POWER) === 'kW' ? c.power : c.power / 1000), start, end);
      const addPts = combine({ add: src.add }, 6e4, (c) => c.add, start, end);
      series = [
        { name: t('Wärme'), color: 'var(--s1)', points: meanBuckets(heatPts, 6e5) },
        { name: t('Strom'), color: 'var(--s2)', points: meanBuckets(powerPts, 6e5) },
        // erst seit 21.11.2026 aufgezeichnet; ohne Lauf nur eine Nulllinie, dann weglassen
        ...(src.add.some((p) => p.v > 0) ? [{ name: t('Heizstab'), color: 'var(--s3)', points: meanBuckets(addPts, 6e5) }] : [])
      ];
      range = { start, end };
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 300000);
    return () => clearInterval(timer);
  });
</script>

<div class="values">
  <div><div class="label">{t('Wärmeleistung')}</div><div class="v">{heat == null ? '–' : `${fmt(heat, 1)} kW`}</div></div>
  <div><div class="label">{t('Strom')}</div><div class="v">{fmtW(power)}</div></div>
  {#if num(ADD) > 0}<div><div class="label">{t('davon Heizstab')}</div><div class="v">{fmt(num(ADD), 1)} kW</div></div>{/if}
  <div><div class="label">{t('Arbeitszahl jetzt')}</div><div class="v">{cop == null ? '–' : fmt(cop, 1)}</div></div>
  <div><div class="label">{t('Durchfluss')}</div><div class="v">{t('{a} l/min', { a: fmt(num(FLOW), 1) })}</div></div>
</div>
<p class="small muted note">{t('Wärme = Durchfluss × Spreizung Vorlauf/Rücklauf, gerechnet mit Wasser. Arbeitszahl nur bei laufendem Verdichter. Der Strom enthält den Heizstab.')}</p>
{#if error}
  <p class="problem small">{t('Verlauf nicht geladen: {error}', { error })}</p>
{:else}
  <Chart {series} kind="area" unit="kW" digits={2} height={150} start={range.start} end={range.end}
    label={t('Wärme- und Stromleistung der Wärmepumpe, {hours} Stunden', { hours })} />
{/if}

<style>
  .note { margin: 0.1rem 0 0.4rem; }
</style>
