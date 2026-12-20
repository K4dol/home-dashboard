<script>
  import { t } from '$lib/i18n.svelte.js';
  // Tageswerte der Strombilanz als eine Karte: view = balance (Herkunft, Autarkie),
  // pv (Ertrag je Anlage) oder consumers (Wärmepumpe, Auto, Rest)
  import { energyDays, pvStrings, sum } from '$lib/energy.js';
  import { midday } from '$lib/stats.js';
  import { fmt, fmtDate } from '$lib/format.js';
  import Chart from './Chart.svelte';

  let { view = 'balance', days = 30 } = $props();

  let rows = $state(null);
  let error = $state('');

  async function refresh() {
    try {
      rows = await energyDays(days);
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 1800000);
    return () => clearInterval(timer);
  });

  const full = $derived((rows ?? []).filter((r) => r.home != null));
  const range = $derived(rows?.length ? { start: rows[0].t, end: rows.at(-1).t + 864e5 } : { start: null, end: null });
  const col = (list, f) => list.map((r) => ({ t: midday(r.t), v: f(r) }));
  const pct = (a, b) => (b > 0 ? (a / b) * 100 : null);

  const tot = $derived.by(() => {
    const home = sum(full, 'home');
    const imp = sum(full, 'imp');
    const exp = sum(full, 'exp');
    const pv = sum(full, 'pvSum');
    const wp = sum(full, 'wp');
    const car = sum(full, 'car');
    return {
      home, imp, exp, pv, wp, car,
      autarky: pct(home - imp, home),
      ownUse: pct(pv - exp, pv),
      perDay: full.length ? home / full.length : null
    };
  });

  const pvTotals = $derived(pvStrings().map((p) => ({ ...p, kwh: (rows ?? []).reduce((s, r) => s + r.pv[p.key], 0) })));
  const best = $derived((rows ?? []).reduce((b, r) => (!b || r.pvSum > b.pvSum ? r : b), null));
</script>

{#if error}
  <p class="problem small">{t('Statistik nicht geladen: {error}', { error })}</p>
{:else if rows}
  {#if view === 'balance'}
    <div class="head">
      <div>
        <div class="label">{t('Autarkie {days} Tage', { days })}</div>
        <div class="value">{fmt(tot.autarky, 0)} %</div>
      </div>
      <p class="small muted">{t('So viel vom Verbrauch kam aus PV und Akku statt aus dem Netz.')}</p>
    </div>
    <div class="values">
      <div><div class="label">{t('Verbrauch')}</div><div class="v">{fmt(tot.home, 0)} kWh</div></div>
      <div><div class="label">{t('Je Tag')}</div><div class="v">{fmt(tot.perDay, 1)} kWh</div></div>
      <div><div class="label">{t('PV-Ertrag')}</div><div class="v">{fmt(tot.pv, 0)} kWh</div></div>
      <div><div class="label">{t('Netzbezug')}</div><div class="v">{fmt(tot.imp, 0)} kWh</div></div>
      <div><div class="label">{t('Einspeisung')}</div><div class="v">{fmt(tot.exp, 0)} kWh</div></div>
      <div><div class="label">{t('PV selbst genutzt')}</div><div class="v">{fmt(tot.ownUse, 0)} %</div></div>
    </div>
    <h3 class="label sub">{t('Verbrauch nach Herkunft')}</h3>
    <Chart kind="columns" stacked unit="kWh" digits={1} height={160} daily {...range}
      label={t('Hausverbrauch je Tag nach Herkunft, {days} Tage', { days })}
      series={[
        { name: t('PV und Akku'), color: 'var(--s1)', points: col(full, (r) => r.self) },
        { name: t('Netz'), color: 'var(--s2)', points: col(full, (r) => r.imp) }
      ]} />
    <h3 class="label sub">{t('Autarkie je Tag')}</h3>
    <Chart kind="columns" unit="%" digits={0} height={110} daily {...range} yMin={0}
      refs={tot.autarky != null ? [{ v: tot.autarky, label: `Ø ${fmt(tot.autarky, 0)} %` }] : []}
      label={t('Autarkie je Tag, {days} Tage', { days })}
      series={[{ name: t('Autarkie'), color: 'var(--s1)', points: col(full.filter((r) => r.home > 0), (r) => pct(r.self, r.home)) }]} />
  {:else if view === 'pv'}
    <div class="values">
      {#each pvTotals as p}
        <div><div class="label">{t('{name} {days} T.', { name: p.name, days })}</div><div class="v">{fmt(p.kwh, 0)} kWh</div></div>
      {/each}
      <div><div class="label">{t('Bester Tag')}</div><div class="v">{best ? `${fmt(best.pvSum, 1)} kWh · ${fmtDate(best.t)}` : '–'}</div></div>
    </div>
    <Chart kind="columns" stacked unit="kWh" digits={1} height={170} daily {...range}
      label={t('PV-Ertrag je Tag und Anlage, {days} Tage', { days })}
      series={pvStrings().map((p, k) => ({ name: p.name, color: `var(--s${k + 1})`, points: col(rows, (r) => r.pv[p.key]) }))} />
  {:else}
    <h3 class="label sub">{t('Je Tag')}</h3>
    <Chart kind="columns" stacked unit="kWh" digits={1} height={170} daily {...range}
      label={t('Verbrauch je Tag nach Verbraucher, {days} Tage', { days })}
      series={[
        { name: t('Wärmepumpe'), color: 'var(--s1)', points: col(full, (r) => r.wp ?? 0) },
        { name: t('Auto'), color: 'var(--s2)', points: col(full, (r) => r.car ?? 0) },
        { name: t('Übriges Haus'), color: 'var(--s3)', points: col(full, (r) => Math.max(0, r.home - (r.wp ?? 0) - (r.car ?? 0))) }
      ]} />
  {/if}
{/if}

<style>
  .head { display: flex; align-items: flex-end; gap: 1rem; padding-bottom: 0.6rem; margin-bottom: 0.3rem; border-bottom: 1px solid var(--rule); }
  .head p { margin: 0; flex: 1; }
  h3.sub { margin: 0.9rem 0 0.2rem; font-weight: 600; }
</style>
