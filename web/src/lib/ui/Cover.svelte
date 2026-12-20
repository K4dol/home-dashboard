<script>
  import { t } from '$lib/i18n.svelte.js';
  import { attr, call, isNone, st } from '$lib/ha.svelte.js';
  import { label as stateLabel } from '$lib/format.js';
  import { mdiArrowDown, mdiArrowUp, mdiStop, mdiWindowShutter, mdiWindowShutterOpen } from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { entity, label } = $props();

  const features = $derived(attr(entity, 'supported_features') ?? 0);
  const pos = $derived(attr(entity, 'current_position'));
  const state = $derived(st(entity));
  const off = $derived(state === 'unavailable');
  const open = $derived(state === 'open' || state === 'opening' || (pos != null && pos > 0));
  let dragging = $state(null);
  const shown = $derived(dragging ?? pos ?? 0);

  async function setPos(e) {
    await call('cover', 'set_cover_position', entity, { position: +e.currentTarget.value });
    dragging = null;
  }
  const sub = $derived(
    off ? t('Nicht erreichbar') : pos != null ? `${stateLabel(state)} · ${pos} %` : state === 'unknown' ? t('Position unbekannt') : stateLabel(state)
  );
</script>

<div class="ctl">
  <span class="ico tone-{open ? 'blue' : 'off'}"><Icon path={open ? mdiWindowShutterOpen : mdiWindowShutter} /></span>
  <div>
    <div class="name">{label}</div>
    <div class="sub">{sub}</div>
  </div>
  <div class="seg" role="group" aria-label={t('{label} steuern', { label })}>
    <button onclick={() => call('cover', 'open_cover', entity)} disabled={off} aria-label={t('Hoch')}><Icon path={mdiArrowUp} /></button>
    {#if features & 8}
      <button onclick={() => call('cover', 'stop_cover', entity)} disabled={off} aria-label={t('Stopp')}><Icon path={mdiStop} /></button>
    {/if}
    <button onclick={() => call('cover', 'close_cover', entity)} disabled={off} aria-label={t('Runter')}><Icon path={mdiArrowDown} /></button>
  </div>
  {#if features & 4}
    <input class="wide tone-blue" type="range" min="0" max="100" value={shown} style="--fill: {shown}%"
      aria-label={t('Position {label}', { label })} oninput={(e) => (dragging = +e.currentTarget.value)} onchange={setPos} />
  {/if}
</div>
