<script>
  import { t } from '$lib/i18n.svelte.js';
  import { attr, call, isNone, isOn, toggle, viaDirect } from '$lib/ha.svelte.js';
  import { mdiLightbulb, mdiLightbulbOff } from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { entity, label } = $props();

  const on = $derived(isOn(entity));
  const off = $derived(isNone(entity));
  const modes = $derived(attr(entity, 'supported_color_modes') ?? []);
  const dimmable = $derived(modes.some((m) => m !== 'onoff'));
  const pct = $derived(attr(entity, 'brightness') != null ? Math.round(attr(entity, 'brightness') / 2.55) : null);

  // Während des Ziehens zeigt der Regler den lokalen Wert, danach wieder den aus HA
  let dragging = $state(null);
  const shown = $derived(dragging ?? pct ?? 100);

  async function commit(e) {
    const v = +e.currentTarget.value;
    await call('light', 'turn_on', entity, { brightness_pct: v });
    dragging = null;
  }
</script>

<div class="ctl">
  <button class="ico tone-{on ? 'amber' : 'off'}" onclick={() => toggle(entity)} disabled={off} aria-label="{label} {on ? 'ausschalten' : 'einschalten'}">
    <Icon path={on ? mdiLightbulb : mdiLightbulbOff} />
  </button>
  <div>
    <div class="name">{label}</div>
    <div class="sub">{off ? t('Nicht erreichbar') : viaDirect(entity) ? t('{a} · direkt, HA erreicht ihn nicht', { a: on ? t('An') : t('Aus') }) : on ? (pct != null ? `${pct} %` : t('An')) : t('Aus')}</div>
  </div>
  <button class="switch" role="switch" aria-checked={on} aria-label={label} disabled={off} onclick={() => toggle(entity)}></button>
  {#if dimmable && on}
    <input
      class="wide tone-amber"
      type="range"
      min="1"
      max="100"
      value={shown}
      style="--fill: {shown}%"
      aria-label={t('Helligkeit {label}', { label })}
      oninput={(e) => (dragging = +e.currentTarget.value)}
      onchange={commit}
    />
  {/if}
</div>
