<script>
  // Karte mit Überschrift (Icon + Titel) und optionalen Aktionen rechts. In einem Arrange-Raster
  // lässt sie sich verschieben; Schlüssel für die Reihenfolge ist die id, sonst der Titel.
  import Icon from './Icon.svelte';
  import Widget from './Widget.svelte';

  let { icon = null, title, id = undefined, actions, children } = $props();
</script>

<Widget key={id ?? title} {title} {icon}>
  <section class="card" {id}>
    <div class="head">
      <h2 class="section-title">
        {#if icon}<Icon path={icon} />{/if}
        {title}
      </h2>
      {@render actions?.()}
    </div>
    {@render children()}
  </section>
</Widget>

<style>
  section { scroll-margin-top: 5rem; }
  .head { display: flex; align-items: center; justify-content: space-between; gap: 0.75rem; margin-bottom: 0.4rem; min-height: 2rem; }
  .head h2 { margin: 0; }
</style>
