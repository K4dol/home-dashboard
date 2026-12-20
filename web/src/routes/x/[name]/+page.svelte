<script>
  // Page of a private extension (web/src/plugins/, see docs/plugins.md)
  import { plugins } from '$lib/plugins.js';
  import { t } from '$lib/i18n.svelte.js';

  let { data } = $props();
  const plugin = $derived(plugins.find((p) => p.page?.key === data.name));
</script>

{#if plugin}
  <plugin.component />
{:else}
  <p class="muted">{t('Diese Seite gibt es nicht.')}</p>
{/if}
