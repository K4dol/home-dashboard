<script>
  import { t } from '$lib/i18n.svelte.js';
  // Kältester Solewert je Tag, nur an Tagen mit Verdichterlauf: Steht die Solepumpe, zeigen die
  // Fühler die Raumtemperatur im Heizraum. Lauf = Tageshöchstwert der Verdichter-Frequenz > 0.
  import { byDay, midday } from '$lib/stats.js';
  import { load } from '$lib/session.svelte.js';
  import { ent } from '$lib/config.svelte.js';
  import Chart from './Chart.svelte';

  let { brineIn, brineOut, days = 60 } = $props();

  const FREQ = $derived(ent('heating', 'compressor_frequency'));

  let series = $state([]);
  let range = $state({ start: null, end: null });
  let error = $state('');

  async function refresh() {
    try {
      const data = await load(`/statistics?entity_id=${[FREQ, brineIn, brineOut].join(',')}&hours=${days * 24}&period=day&types=min,max`);
      const ran = byDay(data[FREQ], 'max');
      const pts = (id) =>
        [...byDay(data[id], 'min')].filter(([t]) => ran.get(t) > 0).map(([t, v]) => ({ t: midday(t), v }));
      series = [
        { name: t('Sole ein'), color: 'var(--s1)', points: pts(brineIn) },
        { name: t('Sole aus'), color: 'var(--s2)', points: pts(brineOut) }
      ];
      range = { start: Date.now() - days * 864e5, end: Date.now() };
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
</script>

{#if error}
  <p class="problem small">{t('Statistik nicht geladen: {error}', { error })}</p>
{:else}
  <Chart {series} unit="°C" digits={1} height={130} daily start={range.start} end={range.end}
    label={t('Sole ein und aus, kältester Wert je Tag mit Verdichterlauf, {days} Tage', { days })} />
{/if}
