<script>
  import { t } from '$lib/i18n.svelte.js';
  // Eine Karte im Raster von Arrange. Außerhalb von Arrange zeigt sie nur ihren Inhalt.
  // Beim Anordnen bleibt der Inhalt geladen (nur ausgeblendet), damit Diagramme nicht neu laden.
  import { getContext, onDestroy, setContext, untrack } from 'svelte';
  import * as i from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { key, title, icon = null, children } = $props();

  const ctx = getContext('arrange');
  // Der Schlüssel gilt ab der Anmeldung; spätere Änderungen zählen nicht
  const reg = ctx?.register(untrack(() => key));
  onDestroy(() => reg?.off());
  // Karten in der Karte (z. B. eine Section) gehören nicht mehr zum Raster
  setContext('arrange', null);
</script>

{#if ctx}
  {@const k = reg.key}
  <div class="widget" class:lifted={ctx.dragging === k} data-widget={k} style:order={ctx.rank(k)}>
    {#if ctx.editing}
      <div class="handle">
        <span
          class="grip"
          aria-hidden="true"
          onpointerdown={(e) => ctx.grab(k, e)}
          onpointermove={ctx.drag}
          onpointerup={ctx.drop}
          onpointercancel={ctx.drop}
        ><Icon path={i.mdiDragVertical} /></span>
        <span class="name">
          {#if icon}<Icon path={icon} />{/if}
          <span class="text">{title}</span>
        </span>
        <button class="step" onclick={() => ctx.move(k, -1)} disabled={ctx.first(k)} aria-label={t('{title} nach oben', { title })}>
          <Icon path={i.mdiArrowUp} />
        </button>
        <button class="step" onclick={() => ctx.move(k, 1)} disabled={ctx.last(k)} aria-label={t('{title} nach unten', { title })}>
          <Icon path={i.mdiArrowDown} />
        </button>
      </div>
    {/if}
    <div class="body" class:hide={ctx.editing}>
      {@render children()}
    </div>
  </div>
{:else}
  {@render children()}
{/if}

<style>
  .widget { min-width: 0; }
  .hide { display: none; }
  .handle {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto auto;
    align-items: center;
    gap: 0.25rem;
    min-height: 3.25rem;
    padding: 0.2rem 0.35rem 0.2rem 0.1rem;
    background: var(--surface);
    border: 1px solid var(--rule);
    border-radius: var(--radius);
    transition: border-color 0.15s, background-color 0.15s;
  }
  .lifted .handle { border-color: var(--chapter); background: var(--sunk); box-shadow: inset 4px 0 0 var(--chapter); }
  .grip {
    display: grid;
    place-items: center;
    width: 2.75rem;
    height: 2.75rem;
    color: var(--muted);
    cursor: grab;
    touch-action: none;
  }
  .lifted .grip { cursor: grabbing; color: var(--chapter); }
  .grip :global(svg) { width: 1.4rem; height: 1.4rem; }
  .name {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    min-width: 0;
    font-weight: 700;
    font-stretch: 92%;
  }
  .text { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .name :global(svg) { width: 1.1rem; height: 1.1rem; color: var(--accent); flex: none; }
  .step {
    display: grid;
    place-items: center;
    width: 2.75rem;
    height: 2.75rem;
    min-height: 0;
    padding: 0;
    border-color: transparent;
    background: none;
  }
  .step :global(svg) { width: 1.25rem; height: 1.25rem; }
  .step:disabled { opacity: 0.25; }
</style>
