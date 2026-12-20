<script>
  import { t } from '$lib/i18n.svelte.js';
  // Heizkreis der Wärmepumpe: Offset als Skala (nur Anzeige, wird an der Wärmepumpe eingestellt),
  // Vorlauf/Soll/Rücklauf und deren Verlauf
  import { attr, isNone, num } from '$lib/ha.svelte.js';
  import { fmt } from '$lib/format.js';
  import HistoryChart from './HistoryChart.svelte';

  let { name, offset, curve, supply, target, ret, hours = 48 } = $props();

  const value = $derived(num(offset));
  const lo = $derived(attr(offset, 'min') ?? -10);
  const hi = $derived(attr(offset, 'max') ?? 10);
  const ticks = $derived(Array.from({ length: hi - lo + 1 }, (_, k) => lo + k));
  const pct = (v) => ((Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo || 1)) * 100;
  const signed = (v, digits = 0) => (v > 0 ? '+' : v < 0 ? '−' : '±') + fmt(Math.abs(v), digits);

  const vSupply = $derived(num(supply));
  const vTarget = $derived(num(target));
  const vRet = $derived(num(ret));
  const temp = (v) => (v == null ? '–' : `${fmt(v, 1)} °C`);
  const note = $derived(
    [curve && !isNone(curve) ? t('Heizkurve {a}', { a: fmt(num(curve), 0) }) : null, t('nur Anzeige, eingestellt an der Wärmepumpe')].filter(Boolean).join(' · ')
  );
  const kelvin = (a, b) => (a == null || b == null ? '–' : `${signed(a - b, 1)} K`);
</script>

<div class="offset">
  <div class="top">
    <span class="label">{t('Offset')}</span>
    <span class="big" class:none={value == null}>{value == null ? '–' : signed(value)}</span>
  </div>
  <div class="scale" role="meter" aria-label={t('Offset {name}', { name })} aria-valuemin={lo} aria-valuemax={hi} aria-valuenow={value ?? undefined}>
    <div class="track">
      {#each ticks as t}
        <i class="tick" class:zero={t === 0} style="left: {pct(t)}%"></i>
      {/each}
      {#if value != null}
        <span class="fill" style="left: {pct(Math.min(0, value))}%; width: {Math.abs(pct(value) - pct(0))}%"></span>
        <span class="mark" style="left: {pct(value)}%"></span>
      {/if}
    </div>
    <div class="ends small muted"><span>{signed(lo)}</span><span>±0</span><span>{signed(hi)}</span></div>
  </div>
  <p class="small muted note">{note}</p>
</div>

<div class="values">
  <div><div class="label">{t('Vorlauf')}</div><div class="v">{temp(vSupply)}</div></div>
  <div><div class="label">{t('Vorlauf Soll')}</div><div class="v">{temp(vTarget)}</div></div>
  <div><div class="label">{t('Rücklauf')}</div><div class="v">{temp(vRet)}</div></div>
  <div><div class="label">{t('Spreizung')}</div><div class="v">{kelvin(vSupply, vRet)}</div></div>
  <div><div class="label">{t('Vorlauf zu Soll')}</div><div class="v">{kelvin(vSupply, vTarget)}</div></div>
</div>

<HistoryChart {hours} unit="°C" height={160} label={t('{name}: Vorlauf, Soll und Rücklauf {hours} Stunden', { name, hours })}
  items={[
    { entity: supply, name: t('Vorlauf'), color: 'var(--s1)' },
    { entity: target, name: t('Vorlauf Soll'), color: 'var(--s2)', dash: true },
    { entity: ret, name: t('Rücklauf'), color: 'var(--s3)' }
  ]} />

<style>
  .offset { padding: 0.2rem 0 0.6rem; border-bottom: 1px solid var(--rule); margin-bottom: 0.4rem; }
  .top { display: flex; align-items: baseline; justify-content: space-between; }
  .big { font-size: 1.6rem; font-weight: 720; font-stretch: 78%; font-variant-numeric: tabular-nums; line-height: 1.1; }
  .big.none { color: var(--muted); }
  .scale { margin-top: 0.45rem; }
  .track { position: relative; height: 0.9rem; }
  .track::before { content: ''; position: absolute; left: 0; right: 0; top: 50%; height: 2px; margin-top: -1px; background: var(--rule-strong); }
  .tick { position: absolute; top: 50%; width: 1px; height: 0.4rem; margin: -0.2rem 0 0 -0.5px; background: var(--rule-strong); }
  .tick.zero { height: 0.9rem; margin-top: -0.45rem; background: var(--muted); }
  .fill { position: absolute; top: 50%; height: 4px; margin-top: -2px; background: var(--accent); border-radius: 1px; }
  .mark {
    position: absolute; top: 50%; width: 0.85rem; height: 0.85rem; margin: -0.425rem 0 0 -0.425rem;
    border-radius: 50%; background: var(--text); box-shadow: 0 0 0 2px var(--surface);
  }
  .ends { display: flex; justify-content: space-between; margin-top: 0.2rem; font-variant-numeric: tabular-nums; }
  .note { margin: 0.35rem 0 0; }
</style>
