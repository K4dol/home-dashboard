<script>
  import { t } from '$lib/i18n.svelte.js';
  // Akku über die letzten Tage: Durchsatz und Vollzyklen (GX-Zähler, DC-seitig), Wirkungsgrad
  // als entladen/geladen, höchster und tiefster Ladestand je Tag
  import { num } from '$lib/ha.svelte.js';
  import { ent } from '$lib/config.svelte.js';
  import { energyDays, sum } from '$lib/energy.js';
  import { byDay, cached, dayStart, midday } from '$lib/stats.js';
  import { fmt } from '$lib/format.js';
  import { load } from '$lib/session.svelte.js';
  import Chart from './Chart.svelte';

  let { days = 30 } = $props();

  const SOC = $derived(ent('energy', 'battery_soc'));
  const MIN_SOC = $derived(ent('energy', 'battery_min_soc'));

  let rows = $state(null);
  let soc = $state([]);
  let error = $state('');

  async function refresh() {
    try {
      const [d, s] = await Promise.all([
        energyDays(days),
        cached(`/statistics?entity_id=${SOC}&hours=${days * 24}&period=day&types=min,max`, load, 1800000)
      ]);
      rows = d;
      const lo = byDay(s[SOC], 'min');
      const hi = byDay(s[SOC], 'max');
      soc = [...hi].filter(([t]) => t < dayStart(Date.now())).map(([t, max]) => ({ t, max, min: lo.get(t) }));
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

  const cap = $derived(num(ent('energy', 'battery_capacity')));
  const st = $derived.by(() => {
    const list = (rows ?? []).filter((r) => r.chg != null && r.dis != null);
    const chg = sum(list, 'chg');
    const dis = sum(list, 'dis');
    const cycles = cap ? dis / cap : null;
    const floor = num(MIN_SOC) ?? 20;
    return {
      chg, dis, cycles,
      perDay: cycles != null && list.length ? cycles / list.length : null,
      eff: chg > 1 ? (dis / chg) * 100 : null,
      full: soc.filter((r) => r.max >= 99).length,
      empty: soc.filter((r) => r.min != null && r.min <= floor + 1).length
    };
  });
  const range = $derived(soc.length ? { start: soc[0].t, end: soc.at(-1).t + 864e5 } : { start: null, end: null });
</script>

{#if error}
  <p class="problem small">{t('Statistik nicht geladen: {error}', { error })}</p>
{:else if rows}
  <div class="values">
    <div><div class="label">{t('Geladen {days} T.', { days })}</div><div class="v">{fmt(st.chg, 0)} kWh</div></div>
    <div><div class="label">{t('Entladen {days} T.', { days })}</div><div class="v">{fmt(st.dis, 0)} kWh</div></div>
    <div><div class="label">{t('Vollzyklen')}</div><div class="v">{fmt(st.cycles, 1)}</div></div>
    <div><div class="label">{t('Zyklen je Tag')}</div><div class="v">{fmt(st.perDay, 2)}</div></div>
    <div><div class="label">{t('Wirkungsgrad')}</div><div class="v">{fmt(st.eff, 0)} %</div></div>
    <div><div class="label">{t('Tage voll / leer')}</div><div class="v">{st.full} / {st.empty}</div></div>
  </div>
  <h3 class="label sub">{t('Ladestand je Tag (höchster und tiefster)')}</h3>
  <Chart unit="%" digits={0} height={130} daily {...range} yMin={0}
    label={t('Höchster und tiefster Akku-Ladestand je Tag, {days} Tage', { days })}
    series={[
      { name: t('Höchster'), color: 'var(--s1)', points: soc.map((r) => ({ t: midday(r.t), v: r.max })) },
      { name: t('Tiefster'), color: 'var(--s2)', points: soc.filter((r) => r.min != null).map((r) => ({ t: midday(r.t), v: r.min })) }
    ]} />
{/if}

<style>
  h3.sub { margin: 0.9rem 0 0.2rem; font-weight: 600; }
</style>
