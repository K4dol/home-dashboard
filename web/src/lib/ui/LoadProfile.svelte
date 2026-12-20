<script>
  import { t } from '$lib/i18n.svelte.js';
  // Typischer Tag: Stundenmittel von Hausverbrauch und PV über die letzten Tage, je Uhrzeit
  // gemittelt. Grundlast = 10-%-Perzentil aller Stundenmittel (nachts laufen oft Wärmepumpe
  // und Akku-Laden mit, ein Nachtmittel wäre zu hoch).
  import { cached } from '$lib/stats.js';
  import { fmt, fmtClock, fmtW } from '$lib/format.js';
  import { load } from '$lib/session.svelte.js';
  import { ent } from '$lib/config.svelte.js';
  import { attr } from '$lib/ha.svelte.js';
  import Chart from './Chart.svelte';

  const RANGES = [
    { days: 1, label: t('1 Tag') },
    { days: 7, label: t('{days} T.', { days: 7 }) },
    { days: 30, label: t('{days} T.', { days: 30 }) },
    { days: 90, label: t('{days} T.', { days: 90 }) },
    { days: 365, label: t('1 Jahr') }
  ];

  let days = $state(30);
  const span = $derived(days === 365 ? t('im letzten Jahr') : days === 1 ? t('in den letzten 24 Stunden') : t('in den letzten {days} Tagen', { days }));

  const HOME = $derived(ent('energy', 'home_power'));
  const SOLAR = $derived(ent('energy', 'pv_power'));

  let profile = $state(null);
  let error = $state('');

  // Statistics come in the sensor's unit; everything below works in W
  const toW = (id) => ({ kW: 1000, MW: 1e6 })[attr(id, 'unit_of_measurement')] ?? 1;

  function byHour(rows = [], k = 1) {
    const s = Array(24).fill(0);
    const n = Array(24).fill(0);
    for (const r of rows) {
      if (!Number.isFinite(r.mean)) continue;
      const h = new Date(typeof r.start === 'number' ? r.start : Date.parse(r.start)).getHours();
      s[h] += r.mean * k;
      n[h] += 1;
    }
    return s.map((x, h) => (n[h] ? x / n[h] : null));
  }

  async function refresh() {
    const want = days;
    try {
      const data = await cached(`/statistics?entity_id=${[HOME, SOLAR].filter(Boolean).join(',')}&hours=${want * 24}&period=hour&types=mean`, load, 1800000);
      if (want !== days) return; // inzwischen anderer Zeitraum gewählt
      const means = (data[HOME] ?? []).map((r) => r.mean * toW(HOME)).filter(Number.isFinite).sort((a, b) => a - b);
      profile = { home: byHour(data[HOME], toW(HOME)), pv: SOLAR ? byHour(data[SOLAR], toW(SOLAR)) : null, base: means.length ? means[Math.floor(means.length * 0.1)] : null };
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

  const day0 = $derived.by(() => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    return d.getTime();
  });
  const pts = (arr) => arr.map((v, h) => (v == null ? null : { t: day0 + h * 36e5 + 18e5, v: v / 1000 })).filter(Boolean);
  const night = $derived(profile?.base ?? null);
  const peak = $derived.by(() => {
    if (!profile) return null;
    let h = null;
    profile.home.forEach((v, k) => {
      if (v != null && (h == null || v > profile.home[h])) h = k;
    });
    return h;
  });
  const pvPeak = $derived.by(() => {
    if (!profile?.pv) return null;
    let h = null;
    profile.pv.forEach((v, k) => {
      if (v != null && (h == null || v > profile.pv[h])) h = k;
    });
    return h != null && profile.pv[h] > 50 ? h : null;
  });
</script>

<div class="seg" role="group" aria-label={t('Zeitraum typischer Tag')}>
  {#each RANGES as r}
    <button aria-pressed={days === r.days} onclick={() => (days = r.days)}>{r.label}</button>
  {/each}
</div>

{#if error}
  <p class="problem small">{t('Statistik nicht geladen: {error}', { error })}</p>
{:else if profile}
  <div class="values">
    <div><div class="label">{t('Grundlast')}</div><div class="v">{fmtW(night)}</div></div>
    <div><div class="label">{t('Grundlast je Jahr')}</div><div class="v">{night == null ? '–' : `${fmt((night * 8.76), 0)} kWh`}</div></div>
    <div><div class="label">{t('Höchster Verbrauch')}</div><div class="v">{peak == null ? '–' : t('{a} Uhr', { a: fmtClock(day0 + peak * 36e5) })}</div></div>
    {#if SOLAR}<div><div class="label">{t('Meiste PV')}</div><div class="v">{pvPeak == null ? '–' : t('{a} Uhr', { a: fmtClock(day0 + pvPeak * 36e5) })}</div></div>{/if}
  </div>
  <Chart kind="area" unit="kW" digits={2} height={160} start={day0} end={day0 + 864e5}
    label={t('Typischer Tag: mittlerer Hausverbrauch und PV-Leistung je Stunde {span}', { span })}
    refs={night != null ? [{ v: night / 1000, label: t('Grundlast') }] : []}
    series={[
      { name: t('Verbrauch'), color: 'var(--s1)', points: pts(profile.home) },
      ...(profile.pv ? [{ name: 'PV', color: 'var(--s2)', points: pts(profile.pv) }] : [])
    ]} />
  <p class="small muted note">
    {t('Mittel je Uhrzeit {span}. Grundlast: In 10 % dieser Stunden lag der Verbrauch darunter.', { span })}
  </p>
{/if}

<style>
  .seg { margin-bottom: 0.6rem; }
  .note { margin: 0.3rem 0 0; }
</style>
