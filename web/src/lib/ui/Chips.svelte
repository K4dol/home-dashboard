<script>
  let { children, center = false } = $props();
</script>

<div class="chips" class:center>{@render children()}</div>

<style>
  .chips { display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 0.5rem 0; }
  .center { justify-content: center; }
</style>
