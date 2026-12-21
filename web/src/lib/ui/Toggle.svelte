<script>
  import { t } from '$lib/i18n.svelte.js';
  // Ein/Aus für Schalter, Modi, Automationen, Sirene, Lüfter
  import { isNone, isOn, st, toggle, viaDirect } from '$lib/ha.svelte.js';
  import { label as stateLabel } from '$lib/format.js';
  import { mdiPowerPlug } from '$lib/icons.js';
  import Icon from './Icon.svelte';

  // onflip ersetzt das einfache Umschalten, wenn mehr dranhängt (bekommt den neuen Zustand)
  let { entity, label, icon = mdiPowerPlug, tone = 'accent', sub = null, confirm = false, confirmOff = false, onflip = null } = $props();

  const on = $derived(isOn(entity));
  const off = $derived(isNone(entity));
  let asking = $state(false);

  function flip() {
    // Heikle Schalter (Sirene) erst nach zweitem Tippen; confirmOff: Ausschalten bricht etwas ab
    if (((confirm && !on) || (confirmOff && on)) && !asking) {
      asking = true;
      setTimeout(() => (asking = false), 4000);
      return;
    }
    asking = false;
    if (onflip) onflip(!on);
    else toggle(entity);
  }
</script>

<div class="ctl">
  <span class="ico tone-{on ? tone : 'off'}"><Icon path={icon} /></span>
  <div>
    <div class="name">{label}</div>
    <div class="sub">{asking ? (on ? t('Nochmal tippen zum Ausschalten') : t('Nochmal tippen zum Einschalten')) : viaDirect(entity) ? t('{a} · direkt, HA erreicht ihn nicht', { a: on ? t('An') : t('Aus') }) : (sub ?? stateLabel(st(entity)))}</div>
  </div>
  {#if asking}
    <button class="danger" onclick={flip}>{on ? t('Ausschalten') : t('Einschalten')}</button>
  {:else}
    <button class="switch" role="switch" aria-checked={on} aria-label={label} disabled={off} onclick={flip}></button>
  {/if}
</div>
