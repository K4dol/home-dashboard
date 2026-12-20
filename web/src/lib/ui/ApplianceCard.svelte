<script>
  // One appliance of the module "appliances": switch or program state, values, more controls,
  // a notice when it needs attention and the power of the last 24 hours.
  import { list } from '$lib/config.svelte.js';
  import { status } from '$lib/appliances.js';
  import { isOn, name, st } from '$lib/ha.svelte.js';
  import { t } from '$lib/i18n.svelte.js';
  import { fmt, fmtW, label } from '$lib/format.js';
  import * as i from '$lib/icons.js';
  import Chip from './Chip.svelte';
  import Chips from './Chips.svelte';
  import Control from './Control.svelte';
  import HistoryChart from './HistoryChart.svelte';
  import Icon from './Icon.svelte';
  import Toggle from './Toggle.svelte';
  import Values from './Values.svelte';

  /** a = appliance from appliances() */
  let { a } = $props();
  const s = $derived(status(a));
  const power = $derived(list(a.power));
  const energy = $derived(list(a.energy));
</script>

{#if a.switch}
  <Toggle entity={a.switch} label={a.name} icon={a.path} tone="accent" sub={s.sub || (isOn(a.switch) ? t('An') : t('Aus'))} />
{:else}
  <Chips>
    <Chip icon={a.path} tone={s.running ? 'green' : s.done ? 'blue' : 'off'} text={s.running || s.done ? s.sub || label(st(a.state)) : label(st(a.state))} />
  </Chips>
{/if}
{#if s.alert}
  <p class="problem small"><Icon path={i.mdiAlertCircleOutline} /> {a.alert_text || t('{name} braucht Aufmerksamkeit.', { name: a.name })}</p>
{/if}
<Values items={[
  ...power.map((id) => ({ entity: id, label: t('Leistung'), format: (v) => fmtW(v) })),
  ...energy.map((id) => ({ entity: id, label: t('Energie'), digits: 2 })),
  a.runtime && { entity: a.runtime, label: t('Laufzeit heute'), format: (v) => (v == null ? '–' : `${fmt(v, 1)} h`) },
  ...list(a.values).map((id) => ({ entity: id, label: null }))
].filter((v) => v && v.entity).map((v) => (v.label ? v : { ...v, label: name(v.entity) }))} />
{#each list(a.controls) as c (c)}
  <Control entity={c} />
{/each}
{#if power.length}
  <h3 class="label">{t('Leistung 24 h')}</h3>
  <HistoryChart hours={24} source="statistics" period="5minute" kind="area" unit="W" digits={0} height={130}
    label={t('Leistung {name} 24 Stunden', { name: a.name })}
    items={power.map((id, n) => ({ entity: id, name: power.length > 1 ? name(id) : t('Leistung'), color: `var(--s${(n % 8) + 1})` }))} />
{/if}

<style>
  h3.label { margin: 0.9rem 0 0.2rem; font-weight: 600; }
</style>
