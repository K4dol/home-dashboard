<script>
  // input_datetime mit Uhrzeit
  import { call, isNone, st } from '$lib/ha.svelte.js';
  import { mdiTimerOutline } from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { entity, label } = $props();
  const value = $derived((st(entity) ?? '').slice(0, 5));
</script>

<div class="ctl">
  <span class="ico tone-accent"><Icon path={mdiTimerOutline} /></span>
  <label class="name" for="time-{entity}">{label}</label>
  <input id="time-{entity}" type="time" value={value} disabled={isNone(entity)}
    onchange={(e) => call('input_datetime', 'set_datetime', entity, { time: `${e.currentTarget.value}:00` })} />
</div>
