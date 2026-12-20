<script>
  // /rooms/ and old links /rooms/#kitchen lead to the tab of the room
  import { goto } from '$app/navigation';
  import { conf } from '$lib/config.svelte.js';
  import { roomHref } from '$lib/rooms.js';
  import { t } from '$lib/i18n.svelte.js';

  $effect(() => {
    if (conf.loaded && conf.rooms.length) goto(roomHref(location.hash.slice(1)), { replaceState: true });
  });
</script>

{#if conf.loaded && !conf.rooms.length}
  <p class="muted">{t('Noch keine Räume eingerichtet – Einstellungen → Einrichtung → Räume.')}</p>
{/if}
