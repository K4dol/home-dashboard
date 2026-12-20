<script>
  // Any entity with the control that fits its domain – for lists from the configuration
  // ("more controls" of appliances, cameras …). Sensors show their value.
  import { attr, isNone, num, st, unit } from '$lib/ha.svelte.js';
  import { fmt, fmtRemaining, label as stateLabel } from '$lib/format.js';
  import { iconPath } from '$lib/iconNames.js';
  import * as i from '$lib/icons.js';
  import Action from './Action.svelte';
  import Climate from './Climate.svelte';
  import Cover from './Cover.svelte';
  import Fan from './Fan.svelte';
  import Light from './Light.svelte';
  import Lock from './Lock.svelte';
  import NumberCtl from './NumberCtl.svelte';
  import Select from './Select.svelte';
  import TimeInput from './TimeInput.svelte';
  import Toggle from './Toggle.svelte';

  /** entity; label = friendly name of HA unless given; icon name or path */
  let { entity, label = null, icon = null, tone = 'accent' } = $props();

  const domain = $derived(entity?.split('.')[0]);
  const name = $derived(label || attr(entity, 'friendly_name') || entity);
  const path = $derived(icon ? iconPath(icon) : undefined);
  function value() {
    if (isNone(entity)) return '–';
    if (domain === 'timer') return st(entity) === 'active' ? fmtRemaining(attr(entity, 'remaining')) : stateLabel(st(entity));
    const v = num(entity);
    return v == null ? stateLabel(st(entity)) : `${fmt(v, 1)} ${unit(entity)}`.trim();
  }
</script>

{#if !entity}
  <!-- nothing configured -->
{:else if domain === 'light'}
  <Light {entity} label={name} />
{:else if ['switch', 'input_boolean', 'automation', 'siren'].includes(domain)}
  <Toggle {entity} label={name} icon={path ?? (domain === 'siren' ? i.mdiAlarmLight : undefined)} {tone} confirm={domain === 'siren'} />
{:else if domain === 'fan'}
  <Fan {entity} label={name} />
{:else if domain === 'cover'}
  <Cover {entity} label={name} />
{:else if domain === 'climate'}
  <Climate {entity} label={name} icon={path} modes />
{:else if domain === 'lock'}
  <Lock {entity} label={name} />
{:else if ['select', 'input_select'].includes(domain)}
  <Select {entity} label={name} icon={path} />
{:else if ['number', 'input_number'].includes(domain)}
  <NumberCtl {entity} label={name} icon={path} />
{:else if domain === 'input_datetime'}
  <TimeInput {entity} label={name} />
{:else if ['button', 'scene', 'script'].includes(domain)}
  <Action {entity} label={name} icon={path ?? i.mdiPlay} {tone} />
{:else}
  <div class="row">
    <span class="muted">{name}</span>
    <strong>{value()}</strong>
  </div>
{/if}

<style>
  .row { display: flex; justify-content: space-between; gap: 1rem; padding: 0.35rem 0; }
</style>
