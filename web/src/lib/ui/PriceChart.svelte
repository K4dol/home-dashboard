<script>
  import { t } from '$lib/i18n.svelte.js';
  // Strompreis je Viertelstunde für heute oder morgen, aus dem data-Attribut des EPEX-Sensors,
  // gestapelt nach Börse netto, Netz + Aufschlag und Steuern.
  import { attr } from '$lib/ha.svelte.js';
  import { fmt, priceParts } from '$lib/format.js';
  import { opt } from '$lib/config.svelte.js';
  import Chart from './Chart.svelte';

  let { entity, day = 0, height = 170 } = $props();


  const range = $derived.by(() => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    d.setDate(d.getDate() + day);
    const s = d.getTime();
    return { start: s, end: s + 864e5 };
  });
  const parts = $derived(
    (attr(entity, 'data') ?? [])
      .map((e) => ({ t: Date.parse(e.start_time), ...priceParts(e.price_per_kwh) }))
      .filter((p) => p.t >= range.start && p.t < range.end)
  );
  const pick = (k) => parts.map((p) => ({ t: p.t, v: p[k] }));
  // Endpreis-Grenzen günstig/teuer als Bezugslinien (Optionen price_cheap / price_expensive)
  const refs = $derived(
    [+(opt('energy', 'price_cheap') ?? 0), +(opt('energy', 'price_expensive') ?? 0)]
      .filter((v) => v > 0)
      .map((v) => ({ v, label: `${fmt(v, 2)} ${opt('energy', 'currency') ?? '€'}` }))
  );
</script>

{#if parts.length}
  <Chart series={[
    { name: t('Strompreis netto'), color: 'var(--s1)', points: pick('net') },
    { name: t('Netzkosten + Aufschlag'), color: 'var(--s2)', points: pick('fees') },
    { name: t('Steuern'), color: 'var(--s3)', points: pick('tax') }
  ]} kind="columns" stacked total={t('Endpreis')} unit="{opt('energy', 'currency') ?? '€'}/kWh" digits={3} {refs}
    start={range.start} end={range.end - 9e5} now={day === 0} {height} label={day ? t('Strompreis morgen') : t('Strompreis heute')} />
{:else}
  <p class="empty">{day ? t('Preise für morgen kommen meist ab 13 Uhr.') : t('Keine Preisdaten.')}</p>
{/if}
