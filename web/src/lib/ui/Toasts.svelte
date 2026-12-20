<script>
  import { toasts } from '$lib/ha.svelte.js';
</script>

<div class="toasts" aria-live="assertive">
  {#each toasts as t (t.id)}
    <div class="toast" role="alert">{t.text}</div>
  {/each}
</div>

<style>
  .toasts {
    position: fixed; z-index: 30; left: 50%; transform: translateX(-50%);
    bottom: calc(1rem + env(safe-area-inset-bottom));
    display: grid; gap: 0.5rem; width: min(30rem, calc(100% - 2rem));
  }
  .toast {
    display: flex; gap: 0.6rem; align-items: baseline;
    background: var(--surface); color: var(--text); border: 1px solid var(--loss);
    border-radius: var(--radius); padding: 0.7rem 0.9rem;
    box-shadow: 0 8px 24px var(--shade);
    animation: toast-in 0.35s var(--ease-out);
  }
  .toast::before { content: ''; flex: none; width: 0.55em; height: 0.55em; border-radius: 1px; background: var(--loss); translate: 0 -0.05em; }
  @keyframes toast-in { from { opacity: 0; transform: translateY(10px); } }
  @media (max-width: 1023px) {
    .toasts { bottom: calc(4.5rem + env(safe-area-inset-bottom)); }
  }
</style>
