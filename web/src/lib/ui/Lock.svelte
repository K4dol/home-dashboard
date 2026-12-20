<script>
  import { t } from '$lib/i18n.svelte.js';
  // Schloss: Verriegeln sofort, Entriegeln nur nach Bestätigung
  import { call, isNone, st } from '$lib/ha.svelte.js';
  import { label as stateLabel } from '$lib/format.js';
  import { mdiLock, mdiLockOpenVariant } from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { entity, label } = $props();

  const state = $derived(st(entity));
  const locked = $derived(state === 'locked');
  const off = $derived(isNone(entity));
  let asking = $state(false);

  function unlock() {
    if (!asking) {
      asking = true;
      setTimeout(() => (asking = false), 5000);
      return;
    }
    asking = false;
    call('lock', 'unlock', entity);
  }
</script>

<div class="ctl">
  <span class="ico tone-{locked ? 'green' : 'red'}"><Icon path={locked ? mdiLock : mdiLockOpenVariant} /></span>
  <div>
    <div class="name">{label}</div>
    <div class="sub">{asking ? t('Wirklich entriegeln?') : stateLabel(state)}</div>
  </div>
  {#if locked}
    <button class:danger={asking} onclick={unlock} disabled={off}>{asking ? t('Ja, entriegeln') : t('Entriegeln')}</button>
  {:else}
    <button class="primary" onclick={() => call('lock', 'lock', entity)} disabled={off}>{t('Verriegeln')}</button>
  {/if}
</div>
