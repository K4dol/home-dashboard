<script>
  import { t } from '$lib/i18n.svelte.js';
  // Knopf im Kapitelfeld: Karten der Seite anordnen. Nur auf Seiten mit Arrange-Raster.
  import { arrange } from '$lib/arrange.svelte.js';
  import * as i from '$lib/icons.js';
  import Icon from './Icon.svelte';
</script>

{#if arrange.page}
  <button
    class="arrange"
    aria-pressed={arrange.editing}
    aria-label={arrange.editing ? t('Anordnen beenden') : t('Karten anordnen')}
    title={arrange.editing ? t('Fertig') : t('Karten anordnen')}
    onclick={() => (arrange.editing = !arrange.editing)}
  >
    <Icon path={arrange.editing ? i.mdiCheck : i.mdiSwapVertical} />
  </button>
{/if}

<svelte:window onkeydown={(e) => e.key === 'Escape' && arrange.editing && (arrange.editing = false)} />

<style>
  .arrange {
    display: inline-grid;
    place-items: center;
    align-self: center;
    width: 2.25rem;
    height: 2.25rem;
    min-height: 0;
    padding: 0;
    border-radius: 3px;
    border: 1px solid color-mix(in srgb, var(--on-chapter) 38%, transparent);
    background: none;
    color: var(--on-chapter);
  }
  .arrange :global(svg) { width: 1.25rem; height: 1.25rem; }
  .arrange[aria-pressed='true'] { background: var(--on-chapter); border-color: var(--on-chapter); color: var(--chapter); }
  @media (hover: hover) { .arrange:hover:not([aria-pressed='true']) { border-color: var(--on-chapter); } }
  .arrange:focus-visible { outline: 2px solid var(--on-chapter); outline-offset: 2px; }
  @media (pointer: coarse) { .arrange { width: 2.75rem; height: 2.75rem; } }
</style>
