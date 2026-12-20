<script>
  import { t } from '$lib/i18n.svelte.js';
  import { attr, call, isNone, isOn, toggle } from '$lib/ha.svelte.js';
  import { mdiFan } from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { entity, label } = $props();

  const on = $derived(isOn(entity));
  const off = $derived(isNone(entity));
  const pct = $derived(attr(entity, 'percentage'));
  let dragging = $state(null);
  const shown = $derived(dragging ?? pct ?? 0);

  async function commit(e) {
    await call('fan', 'set_percentage', entity, { percentage: +e.currentTarget.value });
    dragging = null;
  }
</script>

<div class="ctl">
  <span class="ico tone-{on ? 'cyan' : 'off'}"><Icon path={mdiFan} /></span>
  <div>
    <div class="name">{label}</div>
    <div class="sub">{off ? t('Nicht erreichbar') : on ? `${pct ?? '–'} %` : t('Aus')}</div>
  </div>
  <button class="switch" role="switch" aria-checked={on} aria-label={label} disabled={off} onclick={() => toggle(entity)}></button>
  {#if on && pct != null}
    <input class="wide tone-cyan" type="range" min="0" max="100" step={attr(entity, 'percentage_step') ?? 1} value={shown}
      style="--fill: {shown}%" aria-label={t('Drehzahl {label}', { label })} oninput={(e) => (dragging = +e.currentTarget.value)} onchange={commit} />
  {/if}
</div>
