<script>
  import { t } from '$lib/i18n.svelte.js';
  // Uhrzeit eines input_datetime in Viertelstunden verstellen – am Handy schneller als ein Zeitfeld.
  // Mehrmals Tippen zählt weiter, auch bevor Home Assistant den neuen Wert zurückmeldet.
  import { call, st } from '$lib/ha.svelte.js';
  import { hhmm, minutesOf } from '$lib/automatik.js';
  import * as i from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { entity, label, sub = null, icon = i.mdiAlarm, step = 15 } = $props();

  const value = $derived(minutesOf(st(entity)));
  let pending = $state(null);
  let timer;
  const shown = $derived(pending ?? value);

  $effect(() => {
    if (pending != null && value === pending) pending = null;
  });

  function shift(d) {
    const m = (Math.round((shown + d) / step) * step + 1440) % 1440;
    pending = m;
    clearTimeout(timer);
    timer = setTimeout(() => (pending = null), 4000);
    call('input_datetime', 'set_datetime', entity, { time: `${hhmm(m)}:00` });
  }
</script>

<div class="ctl">
  <span class="ico tone-accent"><Icon path={icon} /></span>
  <div>
    <div class="name">{label}</div>
    {#if sub}<div class="sub">{sub}</div>{/if}
  </div>
  <div class="seg" role="group" aria-label={label}>
    <button onclick={() => shift(-step)} disabled={shown == null} aria-label={t('{label}: {step} Minuten früher', { label, step })}>
      <Icon path={i.mdiMinus} />
    </button>
    <output class="v" aria-live="polite">{shown == null ? '–' : hhmm(shown)}</output>
    <button onclick={() => shift(step)} disabled={shown == null} aria-label={t('{label}: {step} Minuten später', { label, step })}>
      <Icon path={i.mdiPlus} />
    </button>
  </div>
</div>

<style>
  .v {
    display: inline-grid;
    place-items: center;
    min-width: 3.7rem;
    padding: 0 0.35rem;
    border-left: 1px solid var(--rule-strong);
    border-right: 1px solid var(--rule-strong);
    font-weight: 700;
    font-stretch: 86%;
    font-size: 1.02rem;
    font-variant-numeric: tabular-nums;
  }
</style>
