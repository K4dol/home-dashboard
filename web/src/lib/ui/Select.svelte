<script>
  import { t } from '$lib/i18n.svelte.js';
  import { attr, call, isNone, st } from '$lib/ha.svelte.js';
  import { label as stateLabel } from '$lib/format.js';
  import { mdiPalette } from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { entity, label, icon = mdiPalette, labels = {} } = $props();

  const options = $derived(attr(entity, 'options') ?? []);
  const off = $derived(isNone(entity) && !options.length);
  const domain = $derived(entity.split('.')[0]);
</script>

<div class="ctl">
  <span class="ico tone-accent"><Icon path={icon} /></span>
  <label class="name" for="sel-{entity}">{label}</label>
  <select id="sel-{entity}" disabled={off} value={st(entity)}
    onchange={(e) => call(domain, 'select_option', entity, { option: e.currentTarget.value })}>
    {#if off}<option>{t('Nicht erreichbar')}</option>
    {:else if !options.includes(st(entity))}<option value={st(entity)} disabled>–</option>{/if}
    {#each options as o}<option value={o}>{labels[o] ?? stateLabel(o)}</option>{/each}
  </select>
</div>

<style>
  select { max-width: 11rem; }
</style>
