<script>
  // Raster aus Messwerten: [{ entity, label, digits?, format? }]
  import { isNone, num, st, unit } from '$lib/ha.svelte.js';
  import { fmt, label as stateLabel } from '$lib/format.js';

  let { items } = $props();

  function show(it) {
    if (isNone(it.entity)) return '–';
    if (it.format) return it.format(num(it.entity), st(it.entity));
    const v = num(it.entity);
    if (v == null) return stateLabel(st(it.entity));
    return `${fmt(v, it.digits ?? 1)} ${unit(it.entity)}`.trim();
  }
</script>

<div class="values">
  {#each items as it (it.entity + it.label)}
    <div>
      <div class="label">{it.label}</div>
      <div class="v">{show(it)}</div>
    </div>
  {/each}
</div>
