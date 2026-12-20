<script>
  import { t } from '$lib/i18n.svelte.js';
  // Nachtsicht einer Reolink-Kamera: Tag/Nacht-Modus (select.<cam>_day_night_mode) und die
  // Infrarot-LEDs (heißen je nach Modell infrared_… oder infra_red_…). Ohne IR bleibt das Bild
  // nachts dunkel, außer es ist Licht im Raum.
  import { entity, isOn, st } from '$lib/ha.svelte.js';
  import * as i from '$lib/icons.js';
  import Select from './Select.svelte';
  import Toggle from './Toggle.svelte';

  let { cam } = $props();

  const MODES = { auto: t('Automatisch'), color: t('Immer Farbe'), blackwhite: t('Immer Schwarzweiß') };
  const ir = $derived(
    [`switch.${cam}_infrared_lights_in_night_mode`, `switch.${cam}_infra_red_lights_in_night_mode`].find((e) => entity(e))
  );
  const mode = $derived(`select.${cam}_day_night_mode`);
</script>

{#if entity(mode)}
  <Select entity={mode} label={t('Bildmodus')} icon={i.mdiThemeLightDark} labels={MODES} />
{/if}
{#if ir}
  <Toggle entity={ir} label={t('Infrarot-LEDs')} icon={i.mdiLedOn}
    sub={isOn(ir) ? t('Leuchten nachts (rotes Glimmen an der Kamera)') : t('Aus – nachts nur mit Licht im Raum zu sehen')} />
{/if}
{#if st(mode) === 'color'}
  <p class="muted small">{t('„Immer Farbe“ schaltet nie auf Nachtsicht – im Dunkeln bleibt das Bild schwarz.')}</p>
{/if}
