<script>
  // Knopf-Chip für Szenen, Skripte und button.*: kurzes Häkchen als Rückmeldung
  import { call, isNone, name } from '$lib/ha.svelte.js';
  import { mdiCheckCircle } from '$lib/icons.js';
  import Chip from './Chip.svelte';

  let { entity, label = null, icon, tone = 'accent', confirm = null } = $props();

  let done = $state(false);
  let busy = $state(false);
  let asking = $state(false);
  const domain = $derived(entity.split('.')[0]);
  const text = $derived(asking ? confirm : (label ?? name(entity).replace(/^.*?(Szene|Scene)\s*/i, '')));

  async function run() {
    if (confirm && !asking) {
      asking = true;
      setTimeout(() => (asking = false), 4000);
      return;
    }
    asking = false;
    busy = true;
    const ok = await call(domain, domain === 'button' ? 'press' : 'turn_on', entity);
    busy = false;
    if (ok) {
      done = true;
      setTimeout(() => (done = false), 1500);
    }
  }
</script>

<Chip icon={done ? mdiCheckCircle : icon} tone={done ? 'green' : asking ? 'red' : tone} {text} onclick={run} busy={busy || isNone(entity) && domain !== 'button' && domain !== 'scene'} />
