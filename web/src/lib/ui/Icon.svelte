<script>
  let { path, label = null, class: cls = 'i' } = $props();
</script>

<svg class={cls} viewBox="0 0 24 24" role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : 'true'}>
  <path d={path} fill="currentColor" />
</svg>
