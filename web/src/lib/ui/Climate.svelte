<script>
  import { t } from '$lib/i18n.svelte.js';
  // Solltemperatur mit −/+ (gesammelt gesendet) und optional die Betriebsarten;
  // readonly zeigt nur Betriebsart und Zustand
  import { attr, call, st } from '$lib/ha.svelte.js';
  import { fmt, label as stateLabel } from '$lib/format.js';
  import { mdiFire, mdiMinus, mdiPlus, mdiSnowflake, mdiThermometer } from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { entity, label, modes = false, readonly = false, icon = mdiThermometer } = $props();

  const state = $derived(st(entity));
  const off = $derived(state === 'unavailable');
  const current = $derived(attr(entity, 'current_temperature'));
  const target = $derived(attr(entity, 'temperature'));
  const action = $derived(attr(entity, 'hvac_action'));
  const step = $derived(attr(entity, 'target_temp_step') ?? 0.5);
  const min = $derived(attr(entity, 'min_temp') ?? 5);
  const max = $derived(attr(entity, 'max_temp') ?? 35);
  const hvacModes = $derived(attr(entity, 'hvac_modes') ?? []);

  let pending = $state(null);
  let timer;
  const shown = $derived(pending ?? target);

  function bump(dir) {
    const base = pending ?? target;
    if (base == null) return;
    pending = Math.min(max, Math.max(min, Math.round((base + dir * step) / step) * step));
    clearTimeout(timer);
    // Mehrere Tipper hintereinander = ein Aufruf
    timer = setTimeout(async () => {
      await call('climate', 'set_temperature', entity, { temperature: pending });
      pending = null;
    }, 900);
  }

  const tone = $derived(
    action === 'heating' || action === 'preheating' ? 'red' : action === 'cooling' ? 'blue' : state === 'off' ? 'off' : 'accent'
  );
  const actionIcon = $derived(action === 'cooling' || state === 'cool' ? mdiSnowflake : action === 'heating' ? mdiFire : icon);
  const sub = $derived(
    off
      ? t('Nicht erreichbar')
      : [current != null ? `${fmt(current, 1)} °C` : null, action ? stateLabel(action) : stateLabel(state)].filter(Boolean).join(' · ')
  );
</script>

<div class="ctl">
  <span class="ico tone-{tone}"><Icon path={actionIcon} /></span>
  <div>
    <div class="name">{label}</div>
    <div class="sub">{sub}</div>
  </div>
  {#if readonly}
    <span class="pill neutral">{stateLabel(state)}</span>
  {:else if target != null || pending != null}
    <div class="stepper" role="group" aria-label={t('Solltemperatur {label}', { label })}>
      <button class="icon-btn" onclick={() => bump(-1)} disabled={off || shown <= min} aria-label={t('Kälter')}><Icon path={mdiMinus} /></button>
      <span class="t" class:pending={pending != null} aria-live="polite">{fmt(shown, 1)}°</span>
      <button class="icon-btn" onclick={() => bump(1)} disabled={off || shown >= max} aria-label={t('Wärmer')}><Icon path={mdiPlus} /></button>
    </div>
  {:else}
    <span class="muted small">{stateLabel(state)}</span>
  {/if}
  {#if modes && !readonly && hvacModes.length}
    <div class="wide seg modes" role="group" aria-label={t('Betriebsart {label}', { label })}>
      {#each hvacModes as m}
        <button aria-pressed={state === m} disabled={off} onclick={() => call('climate', 'set_hvac_mode', entity, { hvac_mode: m })}>
          {stateLabel(m)}
        </button>
      {/each}
    </div>
  {/if}
</div>

<style>
  .stepper { display: flex; align-items: center; gap: 0.35rem; }
  .t { min-width: 3.2rem; text-align: center; font-weight: 700; font-size: 1.1rem; font-variant-numeric: tabular-nums; }
  .t.pending { color: var(--accent); }
  .modes { display: flex; width: 100%; }
  .modes button { flex: 1; padding-inline: 0.4rem; font-size: 0.85rem; }
</style>
