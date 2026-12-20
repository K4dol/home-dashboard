<script>
  import Icon from './Icon.svelte';

  let { icon = null, tone = 'off', text = '', href = null, onclick = null, title = undefined, busy = false } = $props();
</script>

{#snippet body()}
  {#if icon}<span class="ci tone-{tone}"><Icon path={icon} /></span>{/if}
  {#if text}<span>{text}</span>{/if}
{/snippet}

{#if href}
  <a class="chip" {href} {title}>{@render body()}</a>
{:else if onclick}
  <button class="chip" {onclick} {title} aria-label={text ? undefined : title} disabled={busy}>{@render body()}</button>
{:else}
  <span class="chip" {title}>{@render body()}</span>
{/if}

<style>
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.3rem 0.7rem 0.3rem 0.5rem;
    min-height: 2.1rem;
    border: 1px solid var(--rule);
    border-radius: 3px;
    background: var(--surface);
    color: var(--text);
    font-size: 0.87rem;
    font-weight: 580;
    font-stretch: 94%;
    font-variant-numeric: tabular-nums;
    text-decoration: none;
    white-space: nowrap;
    line-height: 1.2;
  }
  a.chip, button.chip { cursor: pointer; }
  @media (hover: hover) { a.chip:hover, button.chip:hover:not(:disabled) { border-color: var(--rule-strong); } }
  a.chip:active, button.chip:active:not(:disabled) { background: var(--sunk); }
  .ci { color: var(--tone); display: inline-grid; }
  .ci :global(svg) { width: 1.1rem; height: 1.1rem; }
  @media (pointer: coarse) {
    .chip { min-height: 2.5rem; padding-inline: 0.6rem 0.85rem; }
  }
</style>
