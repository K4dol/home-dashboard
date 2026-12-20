<script>
  import { t } from '$lib/i18n.svelte.js';
  // Logbuch der letzten Stunden für eine oder mehrere Entitäten
  import { load } from '$lib/session.svelte.js';
  import { fmtClock, fmtDay, label } from '$lib/format.js';

  let { entities, hours = 24, limit = 12, names = {} } = $props();

  let rows = $state([]);
  let error = $state('');

  async function refresh() {
    try {
      const lists = await Promise.all(entities.map((e) => load(`/logbook?entity_id=${e}&hours=${hours}`)));
      rows = lists.flat().sort((a, b) => b.when.localeCompare(a.when)).slice(0, limit);
      error = '';
    } catch (e) {
      error = e.message;
    }
  }
  $effect(() => {
    refresh();
    const timer = setInterval(refresh, 60000);
    return () => clearInterval(timer);
  });
  const today = new Date().toDateString();
</script>

{#if error}
  <p class="problem small">{t('Logbuch nicht geladen: {error}', { error })}</p>
{:else if !rows.length}
  <p class="empty">{t('Keine Ereignisse in den letzten {hours} Stunden.', { hours })}</p>
{:else}
  <ul>
    {#each rows as r}
      <li>
        <span class="when muted">{new Date(r.when).toDateString() === today ? fmtClock(r.when) : `${fmtDay(r.when)} ${fmtClock(r.when)}`}</span>
        <span>{names[r.entity_id] ?? r.name} <span class="muted">{r.state ? label(r.state) : r.message}</span></span>
      </li>
    {/each}
  </ul>
{/if}

<style>
  ul { list-style: none; margin: 0; padding: 0; }
  li { display: grid; grid-template-columns: 6.5rem 1fr; gap: 0.5rem; padding: 0.35rem 0; border-bottom: 1px solid var(--border); font-size: 0.9rem; }
  li:last-child { border-bottom: none; }
  .when { font-variant-numeric: tabular-nums; }
</style>
