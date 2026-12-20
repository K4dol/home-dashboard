<script>
  // Kapitelfeld: öffnet jeden Bereich als flache Farbfläche mit Seitentitel und den Reitern der
  // Seiten dieses Bereichs. Die Übersicht legt ihre Kennzahlen als Inhalt hinein.
  import { page } from '$app/state';
  import { t } from '$lib/i18n.svelte.js';
  import { pageLabel } from '$lib/pages.js';

  let { title, pages = [], aside = null, children = null, small = false } = $props();
  const here = (p) => page.url.pathname === p.href;
</script>

<section class="chapter" class:small>
  <div class="inner">
    <div class="titlerow">
      <h1>{title}</h1>
      {@render aside?.()}
    </div>
    {#if pages.length > 1}
      <nav class="subtabs" aria-label={t('Seiten in diesem Bereich')}>
        {#each pages as p (p.href)}
          <a href={p.href} aria-current={here(p) ? 'page' : undefined}>{pageLabel(p, 'short')}</a>
        {/each}
      </nav>
    {/if}
    {@render children?.()}
  </div>
</section>

<style>
  .chapter {
    view-transition-name: chapter;
    background: var(--chapter);
    color: var(--on-chapter);
    margin: 0 -1rem 1.1rem;
  }
  .inner { max-width: 1280px; margin: 0 auto; padding: 0.4rem 1rem 1.15rem; }
  .titlerow { display: flex; align-items: baseline; justify-content: space-between; gap: 0.5rem 1rem; flex-wrap: wrap; }
  h1 { margin: 0; color: var(--on-chapter); font-size: 2rem; font-weight: 780; font-stretch: 80%; letter-spacing: -0.015em; }
  .small h1 { font-size: 0.95rem; font-weight: 640; font-stretch: 92%; letter-spacing: 0; color: var(--on-chapter-soft); }
  .titlerow :global(.aside) { color: var(--on-chapter-soft); font-size: 0.85rem; }

  .subtabs {
    display: flex;
    gap: 0.35rem;
    margin: 0.85rem -1rem -0.25rem;
    padding: 0 1rem 0.1rem;
    overflow-x: auto;
    scrollbar-width: none;
    scroll-snap-type: x proximity;
  }
  .subtabs::-webkit-scrollbar { display: none; }
  .subtabs a {
    flex: none;
    scroll-snap-align: start;
    display: inline-flex;
    align-items: center;
    min-height: 2.25rem;
    padding: 0 0.85rem;
    border-radius: 3px;
    border: 1px solid color-mix(in srgb, var(--on-chapter) 38%, transparent);
    color: var(--on-chapter);
    font-size: 0.86rem;
    font-weight: 600;
    font-stretch: 92%;
    text-decoration: none;
    white-space: nowrap;
    transition: background-color 0.18s, color 0.18s, border-color 0.18s;
  }
  .subtabs a[aria-current='page'] { background: var(--on-chapter); border-color: var(--on-chapter); color: var(--chapter); }
  @media (hover: hover) {
    .subtabs a:not([aria-current='page']):hover { border-color: var(--on-chapter); }
  }
  .subtabs a:focus-visible { outline: 2px solid var(--on-chapter); outline-offset: 2px; }

  @media (pointer: coarse) { .subtabs a { min-height: 2.6rem; } }

  /* Desktop: Kapitel als Fläche über dem Inhalt, Ecken wie die Karten darunter */
  @media (min-width: 1024px) {
    .chapter { margin: 0 0 1.4rem; border-radius: var(--radius); }
    .inner { padding: 1.4rem 1.5rem 1.3rem; }
    h1 { font-size: 2.4rem; }
    .small h1 { font-size: 1rem; }
    .subtabs { margin: 1.1rem 0 0; padding: 0; overflow: visible; flex-wrap: wrap; }
  }
</style>
