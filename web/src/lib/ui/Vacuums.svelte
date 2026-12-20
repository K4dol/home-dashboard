<script>
  // Staubsauger je Geschoss: oben umschalten, darunter Steuerung und Karte des gewählten.
  // Die Wahl merkt sich dieser Browser; ein Punkt zeigt, welcher gerade unterwegs ist.
  import { active, robot, robots } from '$lib/vacuum.js';
  import { t } from '$lib/i18n.svelte.js';
  import Vacuum from './Vacuum.svelte';

  const KEY = 'zuhause-staubsauger';

  function stored() {
    try {
      return localStorage.getItem(KEY);
    } catch {
      return null;
    }
  }

  let key = $state(robot(stored())?.key);
  const shown = $derived(robot(key));

  function choose(k) {
    key = k;
    try {
      localStorage.setItem(KEY, k);
    } catch {
      // ohne Speicher gilt beim nächsten Mal wieder der erste
    }
  }
</script>

{#if robots().length > 1}
  <div class="seg floors" role="group" aria-label={t('Sauger wählen')}>
    {#each robots() as r (r.key)}
      <button aria-pressed={r.key === key} onclick={() => choose(r.key)}>
        {r.floor || r.name}
        {#if active(r)}<span class="dot" title={t('Unterwegs')}></span>{/if}
      </button>
    {/each}
  </div>
{/if}

{#if shown}
  {#key shown.key}
    <Vacuum robot={shown} />
  {/key}
{/if}

<style>
  .floors { display: flex; width: 100%; margin-bottom: 0.7rem; }
  .floors button { flex: 1; display: inline-flex; justify-content: center; align-items: center; gap: 0.4rem; padding: 0.45rem 0.6rem; }
  .dot { width: 0.5rem; height: 0.5rem; border-radius: 50%; background: var(--green); box-shadow: 0 0 0 2px var(--surface); }
</style>
