<script>
  // Wake light and wake-up times (module "automation"); they also start the morning ramp
  import { ent } from '$lib/config.svelte.js';
  import { t } from '$lib/i18n.svelte.js';
  import * as i from '$lib/icons.js';
  import TimeStep from './TimeStep.svelte';
  import Toggle from './Toggle.svelte';

  const A = (role) => ent('automation', role);
</script>

{#if A('sleep_in')}
  <Toggle entity={A('sleep_in')} label={t('Morgen ausschlafen')} icon={i.mdiSleep} tone="blue"
    sub={t('Nächster Morgen ohne Wecklicht, die Morgenrampe läuft trotzdem; ab Mittag wieder normal')} />
{/if}
{#if A('wake_light')}
  <Toggle entity={A('wake_light')} label={t('Wecklicht')} icon={i.mdiWeatherSunsetUp} tone="amber"
    sub={t('15 min Sonnenaufgang bis zur Aufstehzeit, 1 h danach aus')} />
{/if}
{#if A('wake_workday')}
  <TimeStep entity={A('wake_workday')} label={t('Aufstehen Mo–Fr')} sub={t('Werktage laut Kalender')} />
{/if}
{#if A('wake_weekend')}
  <TimeStep entity={A('wake_weekend')} label={t('Aufstehen Sa, So, Feiertag')} />
{/if}
{#if A('wake_light_weekend')}
  <Toggle entity={A('wake_light_weekend')} label={t('Wecklicht auch am Wochenende')} icon={i.mdiWeatherSunsetUp}
    tone="amber" sub={t('Sonst nur die Morgenrampe')} />
{/if}
