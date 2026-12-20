<script>
  import { t } from '$lib/i18n.svelte.js';
  // Stromkosten aus Netzbezug je Stunde × Endpreis der Stunde (EPEX inkl. Aufschlag und USt.).
  // Vergleich: bezahlter Ø-Preis gegen den Ø-Preis aller Stunden – zeigt, ob der Bezug in günstige
  // Stunden fällt (Dynamic ESS, Auto, Wärmepumpe). Einspeisevergütung ist nicht berücksichtigt.
  import { byDay, cached, dayStart, midday } from '$lib/stats.js';
  import { fmt, fmtEur } from '$lib/format.js';
  import { load } from '$lib/session.svelte.js';
  import { ent } from '$lib/config.svelte.js';
  import Chart from './Chart.svelte';

  let { days = 30 } = $props();

  const IMPORT = $derived(ent('energy', 'grid_import_energy'));
  const PRICE = $derived(ent('energy', 'price'));

  let rows = $state(null);
  let error = $state('');

  async function refresh() {
    try {
      const data = await cached(`/statistics?entity_id=${IMPORT},${PRICE}&hours=${days * 24}&period=hour&types=change,mean`, load, 1800000);
      const imp = byDay(data[IMPORT], 'change');
      const price = byDay(data[PRICE], 'mean');
      rows = [...price].map(([t, p]) => ({ t, p, kwh: Math.max(0, imp.get(t) ?? 0) }));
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

  const s = $derived.by(() => {
    if (!rows?.length) return null;
    const kwh = rows.reduce((a, r) => a + r.kwh, 0);
    const cost = rows.reduce((a, r) => a + r.kwh * r.p, 0);
    const avg = rows.reduce((a, r) => a + r.p, 0) / rows.length;
    // Je Tag: Anteil des Bezugs in Stunden unter dem Tagesmedian
    const perDay = new Map();
    for (const r of rows) (perDay.get(dayStart(r.t)) ?? perDay.set(dayStart(r.t), []).get(dayStart(r.t))).push(r);
    let cheapKwh = 0;
    const daily = [];
    for (const [t, list] of perDay) {
      const sorted = list.map((r) => r.p).sort((a, b) => a - b);
      const median = sorted[Math.floor(sorted.length / 2)];
      cheapKwh += list.filter((r) => r.p <= median).reduce((a, r) => a + r.kwh, 0);
      daily.push({ t: midday(t), v: list.reduce((a, r) => a + r.kwh * r.p, 0) });
    }
    const paid = kwh > 0 ? cost / kwh : null;
    return { kwh, cost, avg, paid, saved: paid != null ? (avg - paid) * kwh : null, cheap: kwh > 0 ? (cheapKwh / kwh) * 100 : null, daily };
  });
  const range = $derived(s?.daily.length ? { start: s.daily[0].t - 432e5, end: s.daily.at(-1).t + 432e5 } : { start: null, end: null });
</script>

{#if error}
  <p class="problem small">{t('Statistik nicht geladen: {error}', { error })}</p>
{:else if s}
  <div class="values">
    <div><div class="label">{t('Kosten {days} Tage', { days })}</div><div class="v">{fmt(s.cost, 0)} €</div></div>
    <div><div class="label">{t('Netzbezug')}</div><div class="v">{fmt(s.kwh, 0)} kWh</div></div>
    <div><div class="label">{t('Bezahlt Ø')}</div><div class="v">{fmtEur(s.paid)}</div></div>
    <div><div class="label">{t('Alle Stunden Ø')}</div><div class="v">{fmtEur(s.avg)}</div></div>
    <div><div class="label">{t('Bezug in günstiger Hälfte')}</div><div class="v">{fmt(s.cheap, 0)} %</div></div>
    <div><div class="label">{t('{a} durch Zeitpunkt', { a: s.saved >= 0 ? t('Gespart') : t('Mehrkosten') })}</div><div class="v">{fmt(Math.abs(s.saved), 0)} €</div></div>
  </div>
  <p class="small muted note">{t('Bezug je Stunde × Endpreis der Stunde, ohne Einspeisevergütung und Grundgebühr.')}</p>
  <Chart kind="columns" unit="€" digits={2} height={130} daily {...range}
    label={t('Stromkosten je Tag, {days} Tage', { days })} series={[{ name: t('Kosten'), color: 'var(--s1)', points: s.daily }]} />
{/if}

<style>
  .note { margin: 0.1rem 0 0.4rem; }
</style>
