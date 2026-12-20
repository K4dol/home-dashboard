<script>
  import { t } from '$lib/i18n.svelte.js';
  // Tageswerte der Wärmepumpe aus der HA-Statistik: Wärme (Heizen, Warmwasser, Heizstab),
  // Arbeitszahl je Tag und die Energie-Signatur (Heizwärme gegen Außentemperatur)
  import { unit } from '$lib/ha.svelte.js';
  import { ent } from '$lib/config.svelte.js';
  import { byDay, dayStart, linearFit, midday } from '$lib/stats.js';
  import { fmt } from '$lib/format.js';
  import { load } from '$lib/session.svelte.js';
  import { mdiFire, mdiThermometer } from '$lib/icons.js';
  import Chart from './Chart.svelte';
  import Scatter from './Scatter.svelte';
  import Section from './Section.svelte';

  let { days = 30, signatureDays = 60 } = $props();

  const H = (role) => ent('heating', role);
  const E = $derived({
    heat: H('energy_heating'),
    water: H('energy_hot_water'),
    heatAll: H('energy_heating_aux'),
    waterAll: H('energy_hot_water_aux'),
    used: H('energy_used'),
    outdoor: H('outdoor_temperature')
  });
  // Energie kommt in der Einheit der Entität (manche Wärmepumpen melden manche Zähler in Wh)
  const toKwh = (id) => (unit(id) === 'Wh' ? 1e-3 : unit(id) === 'MWh' ? 1e3 : 1);

  let rows = $state(null);
  let error = $state('');

  async function refresh() {
    try {
      const ids = Object.values(E).join(',');
      rows = await load(`/statistics?entity_id=${ids}&hours=${signatureDays * 24}&period=day&types=change,mean`);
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

  const d = $derived.by(() => {
    if (!rows) return null;
    const m = Object.fromEntries(
      Object.entries(E).map(([k, id]) => [k, byDay(rows[id], k === 'outdoor' ? 'mean' : 'change', k === 'outdoor' ? 1 : toKwh(id))])
    );
    // HA liefert auch den angefangenen heutigen Tag: der verzerrt Tageswerte und Signatur
    const today = dayStart(Date.now());
    const all = [...new Set(Object.values(m).flatMap((x) => [...x.keys()]))].filter((t) => t < today).sort((a, b) => a - b);
    return all.map((t) => {
      const heat = m.heat.get(t) ?? 0;
      const water = m.water.get(t) ?? 0;
      // Heizstab = Wärme inkl. Zusatzheizung minus Verdichter; Rundungsrauschen weg
      const extra = Math.max(0, (m.heatAll.get(t) ?? heat) - heat) + Math.max(0, (m.waterAll.get(t) ?? water) - water);
      const used = m.used.get(t);
      return { t, heat, water, extra: extra < 0.05 ? 0 : extra, used, outdoor: m.outdoor.get(t) };
    });
  });

  const recent = $derived(d ? d.slice(-days) : []);
  const sum = (k) => recent.reduce((s, r) => s + (r[k] ?? 0), 0);
  const totals = $derived.by(() => {
    const produced = sum('heat') + sum('water') + sum('extra');
    const used = sum('used');
    return { produced, used, extra: sum('extra'), water: sum('water'), cop: used > 0.5 ? produced / used : null };
  });

  const range = $derived(recent.length ? { start: recent[0].t, end: midday(recent.at(-1).t) + 432e5 } : { start: null, end: null });
  const energySeries = $derived.by(() => {
    const s = [
      { name: t('Heizen'), color: 'var(--s1)', points: recent.map((r) => ({ t: midday(r.t), v: r.heat })) },
      { name: t('Warmwasser'), color: 'var(--s2)', points: recent.map((r) => ({ t: midday(r.t), v: r.water })) }
    ];
    if (totals.extra > 0) s.push({ name: t('Heizstab'), color: 'var(--s3)', points: recent.map((r) => ({ t: midday(r.t), v: r.extra })) });
    return s;
  });
  const copSeries = $derived([
    {
      name: t('Arbeitszahl'),
      color: 'var(--s1)',
      points: recent
        .filter((r) => r.used >= 0.3)
        .map((r) => ({ t: midday(r.t), v: (r.heat + r.water + r.extra) / r.used }))
    }
  ]);

  // Energie-Signatur: nur Heizwärme, Tage mit Heizbetrieb bestimmen die Gerade
  const sig = $derived((d ?? []).filter((r) => r.outdoor != null).map((r) => ({ x: r.outdoor, y: r.heat + r.extra, t: r.t })));
  const heating = $derived(sig.filter((p) => p.y >= 1));
  const fit = $derived.by(() => {
    const f = linearFit(heating);
    if (!f) return null;
    // Gerade nur über den Bereich der Heiztage, nicht weit hinaus hochgerechnet
    const xs = heating.map((p) => p.x);
    return { ...f, x0: Math.min(...xs), x1: Math.max(...xs) + 2 };
  });
  const limit = $derived(fit && fit.b < 0 && -fit.a / fit.b <= fit.x1 ? -fit.a / fit.b : null);
</script>

<Section icon={mdiFire} title={t('Wärme pro Tag')}>
  {#if error}
    <p class="problem small">{t('Statistik nicht geladen: {error}', { error })}</p>
  {:else if d}
    <div class="values">
      <div><div class="label">{t('Wärme {days} Tage', { days })}</div><div class="v">{fmt(totals.produced, 0)} kWh</div></div>
      <div><div class="label">{t('Strom {days} Tage', { days })}</div><div class="v">{fmt(totals.used, 0)} kWh</div></div>
      <div><div class="label">{t('Arbeitszahl {days} T.', { days })}</div><div class="v">{fmt(totals.cop, 2)}</div></div>
      <div><div class="label">{t('Warmwasser-Anteil')}</div><div class="v">{totals.produced ? fmt((totals.water / totals.produced) * 100, 0) : '–'} %</div></div>
      <div><div class="label">{t('Heizstab {days} Tage', { days })}</div><div class="v">{fmt(totals.extra, 1)} kWh</div></div>
    </div>
    <Chart series={energySeries} kind="columns" stacked unit="kWh" digits={1} height={170} daily
      start={range.start} end={range.end} label={t('Erzeugte Wärme je Tag, {days} Tage', { days })} />
    <h3 class="label sub">{t('Arbeitszahl je Tag')}</h3>
    <Chart series={copSeries} kind="columns" digits={2} height={130} daily
      start={range.start} end={range.end} refs={totals.cop ? [{ v: totals.cop, label: `Ø ${fmt(totals.cop, 2)}` }] : []}
      label={t('Arbeitszahl je Tag, {days} Tage', { days })} />
  {/if}
</Section>

<Section icon={mdiThermometer} title={t('Energie-Signatur')}>
  {#if d}
    <p class="small muted lead">
      {t('Heizwärme je Tag über der mittleren Außentemperatur, {signatureDays} Tage.', { signatureDays })}
      {#if fit && fit.b < 0}
        {t('Je Grad kälter etwa')} <b>{fmt(-fit.b, 1)} kWh</b> {t('mehr.')}
        {#if limit != null}{t('Heizgrenze laut Ausgleichsgerade bei etwa')} <b>{fmt(limit, 1)} °C</b>.{/if}
      {/if}
    </p>
    <Scatter points={sig} {fit} xUnit="°C" yUnit="kWh" height={200}
      label={t('Heizwärme je Tag gegen mittlere Außentemperatur, {signatureDays} Tage', { signatureDays })} />
  {/if}
</Section>

<style>
  h3.sub { margin: 0.9rem 0 0.2rem; font-weight: 600; }
  .lead { margin: 0 0 0.4rem; }
  .lead b { color: var(--text); font-variant-numeric: tabular-nums; }
</style>
