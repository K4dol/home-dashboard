<script>
  import { t } from '$lib/i18n.svelte.js';
  // number.* / input_number.*: Regler oder −/+ je nach Modus der Entität
  import { attr, call, isNone, num, unit } from '$lib/ha.svelte.js';
  import { fmt } from '$lib/format.js';
  import { mdiMinus, mdiPlus, mdiTarget } from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { entity, label, icon = mdiTarget, slider = null } = $props();

  const domain = $derived(entity.split('.')[0]);
  const min = $derived(attr(entity, 'min') ?? 0);
  const max = $derived(attr(entity, 'max') ?? 100);
  const step = $derived(attr(entity, 'step') ?? 1);
  const useSlider = $derived(slider ?? attr(entity, 'mode') === 'slider');
  const value = $derived(num(entity));
  const off = $derived(isNone(entity));
  const digits = $derived(String(step).split('.')[1]?.length ?? 0);

  let pending = $state(null);
  let timer;
  const shown = $derived(pending ?? value ?? min);

  function send(v) {
    pending = v;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      await call(domain, 'set_value', entity, { value: pending });
      pending = null;
    }, 700);
  }
  const bump = (d) => send(Math.min(max, Math.max(min, +(shown + d * step).toFixed(digits))));
</script>

<div class="ctl">
  <span class="ico tone-accent"><Icon path={icon} /></span>
  <div>
    <div class="name">{label}</div>
    <div class="sub">{off ? t('Nicht erreichbar') : `${fmt(shown, digits)} ${unit(entity)}`}</div>
  </div>
  {#if useSlider}
    <span></span>
    <input class="wide" type="range" {min} {max} {step} value={shown} disabled={off}
      style="--fill: {((shown - min) / (max - min || 1)) * 100}%" aria-label={label}
      oninput={(e) => (pending = +e.currentTarget.value)} onchange={(e) => send(+e.currentTarget.value)} />
  {:else}
    <div class="row">
      <button class="icon-btn" onclick={() => bump(-1)} disabled={off || shown <= min} aria-label={t('Weniger')}><Icon path={mdiMinus} /></button>
      <button class="icon-btn" onclick={() => bump(1)} disabled={off || shown >= max} aria-label={t('Mehr')}><Icon path={mdiPlus} /></button>
    </div>
  {/if}
</div>
