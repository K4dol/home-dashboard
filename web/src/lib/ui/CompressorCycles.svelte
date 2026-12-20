<script>
  import { t } from '$lib/i18n.svelte.js';
  import { ent } from '$lib/config.svelte.js';
  // Takten des Verdichters: Starts und Laufzeiten aus dem Ein/Aus-Verlauf (höchstens 7 Tage
  // Rohverlauf), Laufzeit je Tag aus der Statistik des Betriebsstundenzählers
  import { byDay, dayStart, midday, runs } from '$lib/stats.js';
  import { fmt, fmtHours } from '$lib/format.js';
  import { load } from '$lib/session.svelte.js';
  import Chart from './Chart.svelte';

  let { days = 7, runtimeDays = 30 } = $props();

  const STATUS = $derived(ent('heating', 'compressor'));
  const RUNTIME = $derived(ent('heating', 'runtime'));

  let list = $state(null);
  let runtime = $state([]);
  let error = $state('');

  async function refresh() {
    try {
      const [h, s] = await Promise.all([
        load(`/history?entity_id=${STATUS}&hours=${days * 24}`),
        RUNTIME ? load(`/statistics?entity_id=${RUNTIME}&hours=${runtimeDays * 24}&period=day&types=change`) : {}
      ]);
      list = runs((h[STATUS] ?? []).map((p) => ({ t: Date.parse(p.t), s: p.s })));
      runtime = RUNTIME ? [...byDay(s[RUNTIME])] : [];
      runtime = runtime.map(([t, v]) => ({ t: midday(t), v }));
      error = '';
    } catch (e) {
      error = e.message;
    }
  }

  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 600000);
    return () => clearInterval(timer);
  });

  const started = $derived((list ?? []).filter((r) => r.counted));
  const done = $derived(started.filter((r) => !r.running).map((r) => (r.end - r.start) / 36e5));
  const stats = $derived.by(() => {
    if (!done.length) return { mean: null, min: null, max: null };
    return { mean: done.reduce((a, b) => a + b, 0) / done.length, min: Math.min(...done), max: Math.max(...done) };
  });
  const current = $derived((list ?? []).find((r) => r.running));

  // Starts je Tag; heutiger Tag zählt mit, der angeschnittene erste Tag nicht
  const perDay = $derived.by(() => {
    const today = dayStart(Date.now());
    const out = [];
    for (let k = days - 1; k >= 0; k--) {
      const t = dayStart(today - k * 864e5 + 36e5);
      out.push({ t: midday(t), v: started.filter((r) => dayStart(r.start) === t).length });
    }
    return out;
  });
  const startsPerDay = $derived(perDay.length > 1 ? perDay.slice(0, -1).reduce((s, p) => s + p.v, 0) / (perDay.length - 1) : null);
  const span = (pts) => (pts.length ? { start: pts[0].t - 432e5, end: pts.at(-1).t + 432e5 } : { start: null, end: null });
</script>

{#if error}
  <p class="problem small">{t('Verlauf nicht geladen: {error}', { error })}</p>
{:else if list}
  <div class="values">
    <div><div class="label">{t('Starts {days} Tage', { days })}</div><div class="v">{started.length}</div></div>
    <div><div class="label">{t('Starts je Tag')}</div><div class="v">{fmt(startsPerDay, 1)}</div></div>
    <div><div class="label">{t('Ø Laufzeit je Start')}</div><div class="v">{fmtHours(stats.mean)}</div></div>
    <div><div class="label">{t('Kürzester Lauf')}</div><div class="v">{fmtHours(stats.min)}</div></div>
    <div><div class="label">{t('Längster Lauf')}</div><div class="v">{fmtHours(stats.max)}</div></div>
    <div><div class="label">{t('Läuft seit')}</div><div class="v">{current ? fmtHours((Date.now() - current.start) / 36e5) : t('steht')}</div></div>
  </div>
  <h3 class="label sub">{t('Starts je Tag ({days} Tage)', { days })}</h3>
  <Chart series={[{ name: t('Starts'), color: 'var(--s1)', points: perDay }]} kind="columns" digits={0} height={110} daily
    {...span(perDay)} label={t('Verdichter-Starts je Tag, {days} Tage', { days })} />
  {#if RUNTIME}
    <h3 class="label sub">{t('Laufzeit je Tag ({runtimeDays} Tage)', { runtimeDays })}</h3>
    <Chart series={[{ name: t('Laufzeit'), color: 'var(--s1)', points: runtime }]} kind="columns" unit="h" digits={0} height={120} daily
      {...span(runtime)} label={t('Verdichter-Laufzeit je Tag, {runtimeDays} Tage', { runtimeDays })} />
  {/if}
{/if}

<style>
  h3.sub { margin: 0.9rem 0 0.2rem; font-weight: 600; }
</style>
