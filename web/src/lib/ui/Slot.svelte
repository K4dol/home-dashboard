<script>
  // Place on a page where private extensions (web/src/plugins/) can show up
  import { forSlot } from '$lib/plugins.js';

  let { name } = $props();
  const found = $derived(forSlot(name));
</script>

{#each found as p (p.name)}
  <p.component />
{/each}
