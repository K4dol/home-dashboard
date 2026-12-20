<script>
  // Kachel wie die Mushroom-Template-Karte: Icon im Farbfeld, Titel, Zusatzzeile; Link oder Knopf
  import Icon from './Icon.svelte';

  let { icon, tone = 'off', title, sub = '', href = null, onclick = null, pressed = undefined, busy = false, children } = $props();
</script>

{#snippet body()}
  <span class="ico tone-{tone}"><Icon path={icon} /></span>
  <span class="txt">
    <span class="t">{title}</span>
    {#if sub}<span class="s">{sub}</span>{/if}
  </span>
  {@render children?.()}
{/snippet}

{#if href}
  <a class="card tile" {href}>{@render body()}</a>
{:else if onclick}
  <button class="card tile" {onclick} aria-pressed={pressed} disabled={busy}>{@render body()}</button>
{:else}
  <div class="card tile">{@render body()}</div>
{/if}

<style>
  .tile {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    min-height: 3.9rem;
    padding: 0.7rem 0.85rem;
    color: var(--text);
    text-decoration: none;
    text-align: left;
    width: 100%;
    font: inherit;
    -webkit-tap-highlight-color: transparent;
  }
  a.tile, button.tile { cursor: pointer; font-weight: 400; transition: border-color 0.15s, background-color 0.15s, transform 0.12s var(--ease-out); }
  @media (hover: hover) { a.tile:hover, button.tile:hover:not(:disabled) { border-color: var(--rule-strong); } }
  a.tile:active, button.tile:active:not(:disabled) { background: var(--sunk); transform: scale(0.985); }
  button.tile[aria-pressed='true'] { border-color: var(--chapter); box-shadow: inset 0 0 0 1px var(--chapter); }
  .txt { display: grid; min-width: 0; flex: 1; }
  .t { font-weight: 660; font-stretch: 94%; line-height: 1.3; }
  .s { color: var(--muted); font-size: 0.85rem; line-height: 1.35; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
  .tile:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>
